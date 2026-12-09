"""Turn story-planning text (currently Mermaid flowcharts) into importable route-map plans.

The parser is deliberately pure: it never touches the database. ``parse_mermaid_document`` returns a
plan that the API shows as a preview; the user may adjust node types or drop diagrams, and the
confirmed plan is then validated again and written in one transaction by ``main.py``.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any

MAX_IMPORT_TEXT = 400_000
MAX_IMPORT_NODES = 1_500

FENCE_RE = re.compile(r"^[ \t]*(```+|~~~+)[ \t]*([A-Za-z0-9_-]*)[^\n]*\n(.*?)^[ \t]*\1[ \t]*$", re.MULTILINE | re.DOTALL)
HEADING_RE = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t#]*$", re.MULTILINE)
HEADER_RE = re.compile(r"^(flowchart|graph)(?:\s+(TB|TD|BT|RL|LR))?\s*$", re.IGNORECASE)
NODE_ID_RE = re.compile(r"[\w·‧]+", re.UNICODE)
CLASS_SUFFIX_RE = re.compile(r":::([\w-]+)")
# Arrow forms without inline text. ``|label|`` may follow.
PLAIN_EDGE_RE = re.compile(r"\s*<?(-{2,}>|-{3,}|={2,}>|={3,}|-\.+->|-\.+-|~~~|-{2,}[ox]|={2,}[ox])\s*(?:\|([^|]*)\|)?\s*")
# Arrow forms with inline text, e.g. ``A -- 是 --> B`` or ``A -. 待確認 .-> B``.
TEXT_EDGE_RE = re.compile(r"\s*<?(--|==|-\.)\s+(.+?)\s+(-{2,}>|-{3,}|={2,}>|={3,}|\.+->|\.+-)\s*")
SKIP_STATEMENT_RE = re.compile(r"^(classDef|style|linkStyle|click|direction|accTitle|accDescr|title)\b", re.IGNORECASE)
CLASS_STATEMENT_RE = re.compile(r"^class\s+([^\s]+)\s+([\w-]+)\s*$", re.IGNORECASE)
SUBGRAPH_RE = re.compile(r"^subgraph\b(.*)$", re.IGNORECASE)

# Opening delimiter → (closing delimiter, shape). Longest openers first.
SHAPES: list[tuple[str, str, str]] = [
    ("(((", ")))", "circle"),
    ("([", "])", "stadium"),
    ("[[", "]]", "subroutine"),
    ("[(", ")]", "database"),
    ("((", "))", "circle"),
    ("{{", "}}", "hexagon"),
    ("[/", "/]", "parallelogram"),
    ("[\\", "\\]", "parallelogram"),
    (">", "]", "flag"),
    ("[", "]", "rect"),
    ("(", ")", "round"),
    ("{", "}", "rhombus"),
]

ENDING_CLASS_RE = re.compile(r"end|ending|final|結局", re.IGNORECASE)
NOTE_CLASS_RE = re.compile(r"warn|note|todo|memo|備註|注意", re.IGNORECASE)
TITLE_TYPE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^(注意|備註|待補|待確認|TODO|メモ)[：:]?"), "note"),
    (re.compile(r"^(結局|END\b|Ending|エンディング)", re.IGNORECASE), "ending"),
    (re.compile(r"戰鬥|BOSS戰|Boss 戰|迎戰|戦闘|\bbattle\b|\bboss fight\b", re.IGNORECASE), "battle"),
    (re.compile(r"小遊戲|迷你遊戲|ミニゲーム|mini ?game", re.IGNORECASE), "minigame"),
    (re.compile(r"^(過場|演出|CG|カットシーン|cutscene)", re.IGNORECASE), "cutscene"),
]


class MermaidParseError(ValueError):
    pass


@dataclass
class ParsedNode:
    key: str
    label: str = ""
    shape: str = "rect"
    classes: list[str] = field(default_factory=list)
    explicit: bool = False


@dataclass
class ParsedEdge:
    source: str
    target: str
    label: str
    style: str  # solid | dashed | thick


@dataclass
class ParsedDiagram:
    title: str
    direction: str = "TD"
    nodes: dict[str, ParsedNode] = field(default_factory=dict)
    edges: list[ParsedEdge] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def node(self, key: str) -> ParsedNode:
        if key not in self.nodes:
            self.nodes[key] = ParsedNode(key=key)
        return self.nodes[key]


def clean_label(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'`":
        text = text[1:-1]
    text = re.sub(r"#(\w+|#?\d+);", lambda match: html.unescape(f"&{match.group(1)};"), text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\\n", "\n")
    text = re.sub(r"\*\*|__|`", "", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def clean_heading(value: str) -> str:
    text = re.sub(r"\*\*|__|`", "", value)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return text.strip()


def split_statements(line: str) -> list[str]:
    """Split a Mermaid line on ``;`` while respecting quoted labels."""
    parts: list[str] = []
    current: list[str] = []
    quote = ""
    for char in line:
        if quote:
            current.append(char)
            if char == quote:
                quote = ""
            continue
        if char == '"':
            quote = char
            current.append(char)
        elif char == ";":
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def strip_comment(line: str) -> str:
    quote = False
    for index, char in enumerate(line):
        if char == '"':
            quote = not quote
        elif not quote and line.startswith("%%", index):
            return line[:index]
    return line


def parse_node_spec(text: str, index: int, diagram: ParsedDiagram) -> tuple[str, int]:
    while index < len(text) and text[index] in " \t":
        index += 1
    match = NODE_ID_RE.match(text, index)
    if not match:
        raise MermaidParseError(f"無法辨識節點：{text[index:index + 24]}")
    key = match.group(0)
    index = match.end()
    node = diagram.node(key)
    for opener, closer, shape in SHAPES:
        if not text.startswith(opener, index):
            continue
        start = index + len(opener)
        while start < len(text) and text[start] in " \t":
            start += 1
        if start < len(text) and text[start] == '"':
            closing_quote = text.find('"', start + 1)
            if closing_quote < 0:
                raise MermaidParseError(f"節點 {key} 的引號沒有結束。")
            label = text[start + 1:closing_quote]
            end = text.find(closer, closing_quote + 1)
        else:
            end = text.find(closer, start)
            label = text[start:end] if end >= 0 else ""
        if end < 0:
            raise MermaidParseError(f"節點 {key} 的形狀符號 {opener} 沒有結束。")
        if label.strip():
            node.label = label
        node.shape = shape
        node.explicit = True
        index = end + len(closer)
        break
    class_match = CLASS_SUFFIX_RE.match(text, index)
    if class_match:
        if class_match.group(1) not in node.classes:
            node.classes.append(class_match.group(1))
        index = class_match.end()
    return key, index


def parse_node_group(text: str, index: int, diagram: ParsedDiagram) -> tuple[list[str], int]:
    keys: list[str] = []
    while True:
        key, index = parse_node_spec(text, index, diagram)
        keys.append(key)
        lookahead = index
        while lookahead < len(text) and text[lookahead] in " \t":
            lookahead += 1
        if lookahead < len(text) and text[lookahead] == "&":
            index = lookahead + 1
            continue
        return keys, index


def match_edge(text: str, index: int) -> tuple[str, str, int] | None:
    match = PLAIN_EDGE_RE.match(text, index)
    if match:
        arrow = match.group(1)
        return arrow, clean_label(match.group(2) or ""), match.end()
    match = TEXT_EDGE_RE.match(text, index)
    if match:
        arrow = match.group(1) + match.group(3)
        return arrow, clean_label(match.group(2)), match.end()
    return None


def edge_style(arrow: str) -> str:
    if arrow == "~~~":
        return "invisible"
    if "." in arrow:
        return "dashed"
    if "=" in arrow:
        return "thick"
    return "solid"


def parse_statement(statement: str, diagram: ParsedDiagram) -> None:
    class_match = CLASS_STATEMENT_RE.match(statement)
    if class_match:
        for key in class_match.group(1).split(","):
            key = key.strip()
            if key:
                node = diagram.node(key)
                if class_match.group(2) not in node.classes:
                    node.classes.append(class_match.group(2))
        return
    keys, index = parse_node_group(statement, 0, diagram)
    while index < len(statement):
        edge = match_edge(statement, index)
        if not edge:
            rest = statement[index:].strip()
            if rest:
                diagram.warnings.append(f"略過無法解析的片段：{rest[:40]}")
            return
        arrow, label, index = edge
        targets, index = parse_node_group(statement, index, diagram)
        style = edge_style(arrow)
        if arrow.startswith("<"):
            diagram.warnings.append("雙向箭頭只匯入正向連線。")
        if style != "invisible":
            for source in keys:
                for target in targets:
                    if source == target:
                        diagram.warnings.append(f"略過指向自己的連線：{source}")
                        continue
                    diagram.edges.append(ParsedEdge(source=source, target=target, label=label, style=style))
        keys = targets


def parse_mermaid_flowchart(source: str, title: str) -> ParsedDiagram:
    diagram = ParsedDiagram(title=title)
    header_seen = False
    for raw_line in source.splitlines():
        line = strip_comment(raw_line).strip()
        if not line:
            continue
        if not header_seen:
            header = HEADER_RE.match(line)
            if not header:
                raise MermaidParseError("目前只支援 flowchart／graph 流程圖。")
            diagram.direction = (header.group(2) or "TD").upper()
            header_seen = True
            continue
        for statement in split_statements(line):
            if SKIP_STATEMENT_RE.match(statement):
                continue
            if SUBGRAPH_RE.match(statement) or statement.lower() == "end":
                continue
            try:
                parse_statement(statement, diagram)
            except MermaidParseError as exc:
                diagram.warnings.append(str(exc))
    if not header_seen:
        raise MermaidParseError("找不到 flowchart 或 graph 開頭。")
    return diagram


def infer_node_type(node: ParsedNode, title: str, has_flow_exit: bool) -> str:
    class_text = " ".join(node.classes)
    inferred = "scene"
    if node.shape == "rhombus":
        inferred = "condition"
    elif node.shape == "circle":
        inferred = "junction"
    elif NOTE_CLASS_RE.search(class_text):
        inferred = "note"
    elif ENDING_CLASS_RE.search(class_text):
        inferred = "ending"
    else:
        for pattern, node_type in TITLE_TYPE_RULES:
            if pattern.search(title):
                inferred = node_type
                break
    if inferred == "ending" and has_flow_exit:
        return "scene"
    return inferred


def diagram_plan(diagram: ParsedDiagram, index: int) -> dict[str, Any]:
    flow_exits = {edge.source for edge in diagram.edges if edge.style != "dashed"}
    nodes: list[dict[str, Any]] = []
    for key, node in diagram.nodes.items():
        label = clean_label(node.label) if node.label else key
        lines = label.split("\n") if label else [key]
        title = lines[0][:120] or key
        summary = "\n".join(lines[1:])
        node_type = infer_node_type(node, title, key in flow_exits)
        notes = [f"Mermaid 匯入：{diagram.title} · {key}"]
        if node.classes:
            notes.append(f"Mermaid 類別：{', '.join(node.classes)}")
        nodes.append({
            "key": key, "title": title, "summary": summary, "node_type": node_type,
            "shape": node.shape, "classes": node.classes, "developer_notes": "\n".join(notes),
        })
    node_types = {node["key"]: node["node_type"] for node in nodes}
    edges: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for edge in diagram.edges:
        identity = (edge.source, edge.target, edge.label)
        if identity in seen:
            continue
        seen.add(identity)
        if edge.style == "dashed":
            edge_type = "reference"
        elif node_types.get(edge.source) in {"condition", "choice"} and edge.label:
            edge_type = "condition"
        else:
            edge_type = "normal"
        edges.append({"source": edge.source, "target": edge.target, "label": edge.label[:120], "edge_type": edge_type})
    return {
        "index": index,
        "title": diagram.title,
        "direction": "RIGHT" if diagram.direction in {"LR", "RL"} else "DOWN",
        "include": bool(nodes),
        "nodes": nodes,
        "edges": edges,
        "warnings": list(dict.fromkeys(diagram.warnings)),
    }


def extract_mermaid_sources(text: str, fallback_title: str) -> list[tuple[str, str]]:
    """Return (title, source) pairs from Markdown with fenced blocks, or raw Mermaid text."""
    blocks: list[tuple[str, str]] = []
    last_end = 0
    fences = list(FENCE_RE.finditer(text))
    for number, fence in enumerate(fences, start=1):
        language = fence.group(2).lower()
        body = fence.group(3)
        first_line = next((line.strip() for line in body.splitlines() if line.strip()), "")
        if language != "mermaid" and not HEADER_RE.match(first_line):
            last_end = fence.end()
            continue
        headings = HEADING_RE.findall(text, last_end, fence.start())
        title = clean_heading(headings[-1]) if headings else f"{fallback_title} {len(blocks) + 1}"
        blocks.append((title, body))
        last_end = fence.end()
    if blocks or fences:
        return blocks
    stripped = text.strip()
    first_line = next((line.strip() for line in stripped.splitlines() if strip_comment(line).strip()), "")
    if HEADER_RE.match(strip_comment(first_line).strip()):
        return [(fallback_title, stripped)]
    return []


def parse_mermaid_document(text: str, fallback_title: str = "Mermaid 匯入") -> dict[str, Any]:
    if len(text) > MAX_IMPORT_TEXT:
        raise MermaidParseError("內容過長，請分批匯入。")
    sources = extract_mermaid_sources(text, fallback_title.strip() or "Mermaid 匯入")
    if not sources:
        raise MermaidParseError("找不到 Mermaid 流程圖。請貼上 flowchart／graph 內容，或含 ```mermaid 區塊的 Markdown。")
    diagrams: list[dict[str, Any]] = []
    warnings: list[str] = []
    for index, (title, source) in enumerate(sources):
        try:
            diagrams.append(diagram_plan(parse_mermaid_flowchart(source, title), index))
        except MermaidParseError as exc:
            warnings.append(f"「{title}」未匯入：{exc}")
    if not diagrams:
        raise MermaidParseError(warnings[0] if warnings else "沒有可匯入的流程圖。")
    total = sum(len(diagram["nodes"]) for diagram in diagrams)
    if total > MAX_IMPORT_NODES:
        raise MermaidParseError(f"一次最多匯入 {MAX_IMPORT_NODES} 個節點，目前有 {total} 個。")
    return {"diagrams": diagrams, "warnings": warnings}


# ---------------------------------------------------------------------------
# Chapter outlines: ``## 第 76 章`` → chapter, ``### 76-1 小節`` → scene node.
# ---------------------------------------------------------------------------

MD_HEADING_RE = re.compile(r"^[ \t]{0,3}(#{1,6})[ \t]+(.+?)[ \t#]*$")
FIELD_RE = re.compile(r"^\s*(?:[-*+]\s+)?(?:\*\*|__)?\s*([^*_:：\n]{1,16}?)\s*[:：]\s*(?:\*\*|__)?\s*(?:[:：]\s*)?(.*)$")
BATTLE_MARK_RE = re.compile(r"^[（(]\s*(?:戰鬥|戦闘|battle)\s*[）)]$|^【\s*(?:戰鬥|戦闘)\s*】$", re.IGNORECASE)
RULE_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
PAREN_RE = re.compile(r"[（(][^（）()]*[）)]")
SECTION_CHARACTER_FIELDS = {"本節登場角色", "登場角色", "出場角色", "登場人物", "出場人物", "角色"}
CHAPTER_CHARACTER_FIELDS = {"登場角色", "出場角色", "登場人物", "出場人物"}
ENEMY_FIELDS = {"戰鬥敵人", "敵人", "戰鬥", "Boss", "BOSS"}
LOCATION_FIELDS = {"主要場景", "場景", "地點"}
# Unbolded ``標籤：值`` lines count as fields only for these labels, so dialogue such as ``她說：……`` stays in the summary.
KNOWN_FIELDS = SECTION_CHARACTER_FIELDS | CHAPTER_CHARACTER_FIELDS | ENEMY_FIELDS | LOCATION_FIELDS | {"時間", "目的", "備註", "演出", "BGM", "音樂"}
# English and Japanese outline labels map onto the Chinese field names above (compared case-insensitively).
FIELD_ALIASES = {
    "characters": "登場角色", "character": "登場角色", "cast": "登場角色",
    "time": "時間", "location": "地點", "setting": "地點", "place": "地點",
    "enemies": "戰鬥敵人", "enemy": "戰鬥敵人", "battle": "戰鬥敵人",
    "purpose": "目的", "notes": "備註", "note": "備註", "music": "音樂", "staging": "演出",
    "登場キャラクター": "登場角色", "キャラクター": "登場角色", "時刻": "時間", "場所": "地點",
    "敵": "戰鬥敵人", "戦闘": "戰鬥敵人", "メモ": "備註", "備考": "備註", "音楽": "音樂",
}


def canonical_field(label: str) -> str:
    return FIELD_ALIASES.get(label.casefold(), label)


# Titles for battle nodes created from an outline, in the language the outline was written in.
BATTLE_TITLES = {"zh": ("戰鬥：{}", "（未填寫敵人）"), "en": ("Battle: {}", "(enemies not specified)"), "ja": ("戦闘：{}", "（敵未記入）")}


def label_language(label: str) -> str:
    if label.isascii():
        return "en"
    if re.search(r"[\u3040-\u30ff]|敵$|戦闘", label):
        return "ja"
    return "zh"


def split_names(value: str) -> list[str]:
    """Split a name list on 、，,；; while keeping text inside parentheses together."""
    names: list[str] = []
    depth = 0
    current: list[str] = []
    for char in value:
        if char in "（(":
            depth += 1
        elif char in "）)":
            depth = max(0, depth - 1)
        if depth == 0 and char in "、,，;；/／":
            names.append("".join(current))
            current = []
            continue
        current.append(char)
    names.append("".join(current))
    return [name.strip(" \t*_。.") for name in names if name.strip(" \t*_。.")]


def base_name(value: str) -> str:
    """``皇甫玲（通訊）`` → ``皇甫玲``; the remark is kept separately as a note."""
    return PAREN_RE.sub("", value).strip()


def plain_inline(value: str) -> str:
    text = re.sub(r"\*\*|__|`", "", value)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


@dataclass
class OutlineSection:
    title: str
    characters: list[str] = field(default_factory=list)
    paragraphs: list[str] = field(default_factory=list)
    fields: list[tuple[str, str]] = field(default_factory=list)
    enemies: str = ""
    battle: bool = False
    battle_lang: str = "zh"
    time: str = ""
    location: str = ""


@dataclass
class OutlineChapter:
    title: str
    intro: list[str] = field(default_factory=list)
    fields: list[tuple[str, str]] = field(default_factory=list)
    sections: list[OutlineSection] = field(default_factory=list)


def heading_levels(lines: list[str]) -> tuple[int | None, int]:
    levels = [len(match.group(1)) for line in lines if (match := MD_HEADING_RE.match(line))]
    distinct = sorted(set(levels))
    if not distinct:
        raise MermaidParseError("找不到章節標題。章節大綱請用 ## 標示章節、### 標示小節。")
    # A single top-level heading is the page title, not a chapter.
    if len(distinct) >= 2 and levels.count(distinct[0]) == 1 and len(distinct) >= 3:
        distinct = distinct[1:]
    elif len(distinct) == 2 and levels.count(distinct[0]) == 1 and distinct[0] == 1:
        return None, distinct[1]
    if len(distinct) == 1:
        return None, distinct[0]
    return distinct[0], distinct[1]


def parse_outline(text: str, fallback_title: str) -> list[OutlineChapter]:
    lines = text.replace("\r\n", "\n").split("\n")
    # Fenced code is never outline content.
    cleaned: list[str] = []
    in_fence = False
    for line in lines:
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            continue
        if not in_fence:
            cleaned.append(line)
    chapter_level, section_level = heading_levels(cleaned)
    chapters: list[OutlineChapter] = []
    chapter: OutlineChapter | None = None
    section: OutlineSection | None = None
    for raw in cleaned:
        heading = MD_HEADING_RE.match(raw)
        if heading:
            level, title = len(heading.group(1)), plain_inline(heading.group(2))
            if chapter_level is not None and level == chapter_level:
                chapter = OutlineChapter(title=title)
                chapters.append(chapter)
                section = None
            elif level == section_level:
                if chapter is None:
                    chapter = OutlineChapter(title=fallback_title)
                    chapters.append(chapter)
                section = OutlineSection(title=title)
                chapter.sections.append(section)
            elif section is not None:
                section.paragraphs.append(title)
            continue
        line = raw.strip()
        if not line or RULE_RE.match(line) or line.startswith("<"):
            continue
        line = re.sub(r"^>\s?", "", line)
        if BATTLE_MARK_RE.match(line):
            if section is not None:
                section.battle = True
                section.battle_lang = label_language(line.strip("（）()【】 "))
            continue
        target_fields = section.fields if section is not None else (chapter.fields if chapter is not None else None)
        field_match = FIELD_RE.match(line)
        bold_label = bool(re.match(r"^(?:[-*+]\s+)?(\*\*|__)", line))
        if field_match and target_fields is not None and len(field_match.group(1)) <= 12 and (
            bold_label or canonical_field(plain_inline(field_match.group(1))) in KNOWN_FIELDS
        ):
            label, value = plain_inline(field_match.group(1)), plain_inline(field_match.group(2))
            canonical = canonical_field(label)
            if section is not None and canonical in SECTION_CHARACTER_FIELDS:
                section.characters = split_names(value)
                continue
            if section is not None and canonical == "時間":
                section.time = value
                continue
            if section is not None and canonical in LOCATION_FIELDS and value:
                places = split_names(value)
                section.location = base_name(places[0]) if places else ""
                if len(places) > 1:
                    target_fields.append((label, value))
                continue
            if section is not None and canonical in ENEMY_FIELDS:
                section.enemies = value
                section.battle = True
                section.battle_lang = label_language(label)
                continue
            target_fields.append((label, value))
            continue
        content = plain_inline(re.sub(r"^[-*+]\s+", "", line))
        if not content:
            continue
        if section is not None:
            section.paragraphs.append(content)
        elif chapter is not None:
            chapter.intro.append(content)
    return [item for item in chapters if item.sections or item.intro]


def outline_plan(text: str, fallback_title: str) -> dict[str, Any]:
    chapters = parse_outline(text, fallback_title)
    if not chapters:
        raise MermaidParseError("找不到可匯入的章節或小節。")
    diagrams: list[dict[str, Any]] = []
    for index, chapter in enumerate(chapters):
        chapter_cast = next((split_names(value) for label, value in chapter.fields if canonical_field(label) in CHAPTER_CHARACTER_FIELDS), [])
        sections = chapter.sections or [OutlineSection(title=chapter.title, paragraphs=chapter.intro, characters=chapter_cast)]
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        warnings: list[str] = []
        previous_key = ""
        for number, section in enumerate(sections, start=1):
            key = f"S{number}"
            names = [base_name(name) for name in section.characters]
            remarks = [name for name in section.characters if base_name(name) != name]
            notes = [f"大綱匯入：{chapter.title} · {section.title}"]
            notes += [f"{label}：{value}" for label, value in section.fields if value]
            if remarks:
                notes.append(f"登場備註：{'、'.join(remarks)}")
            title = section.title[:120] or f"第 {number} 節"
            nodes.append({
                "key": key, "title": title, "summary": "\n".join(section.paragraphs)[:4000], "node_type": "scene",
                "shape": "outline", "classes": [], "developer_notes": "\n".join(notes),
                "character_names": list(dict.fromkeys(name for name in names if name)),
                "time": section.time[:120], "location_name": section.location[:120],
            })
            if previous_key:
                edges.append({"source": previous_key, "target": key, "label": "", "edge_type": "normal"})
            previous_key = key
            if section.battle:
                battle_key = f"{key}B"
                title_format, no_enemies = BATTLE_TITLES[section.battle_lang]
                enemies = section.enemies or no_enemies
                nodes.append({
                    "key": battle_key, "title": title_format.format(enemies)[:60], "summary": enemies, "node_type": "battle",
                    "shape": "outline", "classes": [], "developer_notes": f"大綱匯入：{chapter.title} · {section.title} 的戰鬥",
                    "character_names": list(dict.fromkeys(name for name in names if name)),
                    "time": section.time[:120], "location_name": section.location[:120],
                })
                edges.append({"source": key, "target": battle_key, "label": "", "edge_type": "normal"})
                previous_key = battle_key
                if not section.enemies:
                    warnings.append(f"{section.title} 標記了戰鬥但沒有寫戰鬥敵人。")
        summary_parts = chapter.intro + [f"{label}：{value}" for label, value in chapter.fields if value]
        diagrams.append({
            "index": index, "title": chapter.title[:120], "direction": "RIGHT", "include": True,
            "summary": "\n".join(summary_parts)[:4000], "nodes": nodes, "edges": edges, "warnings": warnings,
        })
    total = sum(len(diagram["nodes"]) for diagram in diagrams)
    if total > MAX_IMPORT_NODES:
        raise MermaidParseError(f"一次最多匯入 {MAX_IMPORT_NODES} 個節點，目前有 {total} 個。")
    return {"format": "outline", "diagrams": diagrams, "warnings": [], "connect_chapters": True}


def parse_story_document(text: str, fallback_title: str = "匯入的劇情", source_format: str = "auto") -> dict[str, Any]:
    """Pick the right parser. ``auto`` prefers Mermaid when the text contains a flowchart."""
    if len(text) > MAX_IMPORT_TEXT:
        raise MermaidParseError("內容過長，請分批匯入。")
    if source_format not in {"auto", "mermaid", "outline"}:
        raise MermaidParseError("不支援的匯入格式。")
    if source_format == "mermaid" or (source_format == "auto" and extract_mermaid_sources(text, fallback_title)):
        plan = parse_mermaid_document(text, fallback_title)
        return {"format": "mermaid", "connect_chapters": False, **plan}
    return outline_plan(text, fallback_title)
