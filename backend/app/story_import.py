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
    (re.compile(r"^(注意|備註|待補|待確認|TODO)[：:]?"), "note"),
    (re.compile(r"^(結局|END\b|Ending)", re.IGNORECASE), "ending"),
    (re.compile(r"戰鬥|BOSS戰|Boss 戰|迎戰"), "battle"),
    (re.compile(r"小遊戲|迷你遊戲|mini ?game", re.IGNORECASE), "minigame"),
    (re.compile(r"^(過場|演出|CG)"), "cutscene"),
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
