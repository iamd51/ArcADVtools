"""Plan, validate and simulate edits that an AI agent wants to make to an existing route map.

Everything here is pure: it works on a copy of ``graph_data`` and never touches the database. The result
is a list of normalized operations that ``main.apply_agent_changes`` replays in one transaction, plus a
human-readable description and the flow issues the change would introduce or fix.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable

NODE_TYPES = {"scene", "choice", "condition", "battle", "minigame", "cutscene", "junction", "ending", "note"}
EDGE_TYPES = {"normal", "condition", "choice", "reference"}
STATUSES = {"draft", "in_progress", "review", "final"}
VARIABLE_TYPES = {"boolean", "integer", "string"}
OPERATIONS = {"set", "toggle", "add", "subtract"}
TYPE_LABELS = {
    "scene": "劇情", "choice": "選項", "condition": "條件判定", "battle": "戰鬥", "minigame": "小遊戲",
    "cutscene": "過場", "junction": "匯合", "ending": "結局", "note": "備註",
}
# Agent field name → story node column.
NODE_FIELDS = {
    "title": "title", "summary": "summary", "purpose": "purpose", "status": "status", "time": "time",
    "condition": "condition_expression", "notes": "developer_notes", "type": "node_type",
}
FIELD_LABELS = {
    "title": "標題", "summary": "摘要", "purpose": "目的", "status": "狀態", "time": "時間", "condition": "條件",
    "notes": "開發備註", "type": "類型", "characters": "登場角色", "location": "地點", "chapter": "章節",
}
NODE_WIDTH, NODE_HEIGHT, GAP_X, GAP_Y = 200, 140, 40, 24
MAX_CHANGES = 200


class ChangeError(ValueError):
    pass


@dataclass
class ChangePlan:
    operations: list[dict[str, Any]] = field(default_factory=list)
    descriptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    graph: dict[str, Any] = field(default_factory=dict)


AGENT_MARKERS = {"en": "Created by an AI agent", "ja": "AI エージェントが作成"}


def _agent_marker(graph: dict[str, Any]) -> str:
    """Note added to agent-created nodes, in the project's language (Chinese by default)."""
    language = str((graph.get("project") or {}).get("language") or "")
    return AGENT_MARKERS.get(language.split("-")[0].lower(), "由 AI 代理建立")


def _text(value: Any, limit: int) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return ("" if value is None else str(value)).strip()[:limit]


def _short(value: str, limit: int = 18) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


class _State:
    def __init__(self, graph: dict[str, Any], content: dict[str, dict[str, int]]) -> None:
        self.graph = copy.deepcopy(graph)
        self.content = content
        self.nodes: dict[str, dict[str, Any]] = {node["id"]: node for node in self.graph["nodes"]}
        self.new_keys: dict[str, str] = {}
        self.chapters = self.graph["chapters"]
        self.variables = {item["name"]: item for item in self.graph["variables"]}

    def label(self, node_id: str) -> str:
        node = self.nodes[node_id]
        return f"{node['readable_id']}「{_short(node['title'])}」" if not node_id.startswith("new:") else f"新節點「{_short(node['title'])}」"

    def node(self, reference: Any, *, field_name: str = "node") -> str:
        ref = _text(reference, 200)
        if not ref:
            raise ChangeError(f"缺少 {field_name}。")
        if ref in self.new_keys:
            return self.new_keys[ref]
        for node_id, node in self.nodes.items():
            if node_id == ref or (not node_id.startswith("new:") and node["readable_id"].lower() == ref.lower()):
                return node_id
        matches = [node_id for node_id, node in self.nodes.items() if node["title"] == ref]
        if len(matches) == 1:
            return matches[0]
        raise ChangeError(f"找不到節點「{ref}」。請用 readable_id（例如 SC001）、id，或同一批變更中 add_node 的 key。")

    def chapter(self, reference: Any) -> dict[str, Any] | None:
        ref = _text(reference, 200)
        if not ref:
            return None
        for chapter in self.chapters:
            if ref in {chapter["id"], chapter["title"]}:
                return chapter
        raise ChangeError(f"找不到章節「{ref}」。可用章節：{'、'.join(chapter['title'] for chapter in self.chapters)}")

    def edges_between(self, source: str, target: str, label: Any = None) -> list[dict[str, Any]]:
        found = [edge for edge in self.graph["edges"] if edge["source_node_id"] == source and edge["target_node_id"] == target]
        if label is not None:
            found = [edge for edge in found if edge["label"] == _text(label, 200)]
        return found

    def place(self, node: dict[str, Any], anchor: str | None, chapter_id: str) -> None:
        if anchor and anchor in self.nodes:
            base = self.nodes[anchor]
            x, y = base["position_x"] + NODE_WIDTH + GAP_X, base["position_y"]
        else:
            members = [item for item in self.nodes.values() if item["chapter_id"] == chapter_id and item is not node]
            x = max((item["position_x"] for item in members), default=0) + NODE_WIDTH + GAP_X if members else 0
            y = min((item["position_y"] for item in members), default=0)
        others = [item for item in self.nodes.values() if item is not node]
        while any(abs(item["position_x"] - x) < NODE_WIDTH and abs(item["position_y"] - y) < NODE_HEIGHT for item in others):
            y += NODE_HEIGHT + GAP_Y
        node["position_x"], node["position_y"] = round(x), round(y)


def _names(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [part for part in value.replace("，", "、").replace(",", "、").split("、")]
    if not isinstance(value, list):
        raise ChangeError("characters 必須是名稱陣列。")
    return list(dict.fromkeys(_text(item, 60) for item in value[:40] if _text(item, 60)))


def plan_changes(graph: dict[str, Any], changes: Any, content: dict[str, dict[str, int]] | None = None) -> ChangePlan:
    """Validate ``changes`` in order against a copy of ``graph``. Raises ChangeError on the first problem."""
    if not isinstance(changes, list) or not changes:
        raise ChangeError("changes 必須是至少一項的陣列。")
    if len(changes) > MAX_CHANGES:
        raise ChangeError(f"一次最多 {MAX_CHANGES} 項變更。")
    state = _State(graph, content or {})
    plan = ChangePlan()
    known_characters = {item["name"] for item in graph.get("characters", [])}
    known_locations = {item["name"] for item in graph.get("locations", [])}
    pending_anchor: dict[str, str] = {}

    # Remember where each new node is first connected from, so it can be placed next to it.
    for change in changes:
        if isinstance(change, dict) and change.get("op") == "add_edge":
            pending_anchor.setdefault(_text(change.get("to"), 200), _text(change.get("from"), 200))

    def check_people(names: list[str], location: str) -> None:
        missing = [name for name in names if name not in known_characters]
        if missing:
            plan.warnings.append(f"找不到角色卡：{'、'.join(missing)}（會以文字保留）。")
        if location and location not in known_locations:
            plan.warnings.append(f"找不到地點卡：{location}（會以文字保留）。")

    handlers: dict[str, Callable[[dict[str, Any], int], None]] = {}

    def add_node(change: dict[str, Any], index: int) -> None:
        key = _text(change.get("key"), 80)
        if not key:
            raise ChangeError(f"第 {index} 項 add_node 需要 key，之後的變更用它指向這個新節點。")
        if key in state.new_keys or any(not node_id.startswith("new:") and node["readable_id"].lower() == key.lower() for node_id, node in state.nodes.items()):
            raise ChangeError(f"key「{key}」重複或與現有節點編號相同，請換一個。")
        node_type = _text(change.get("type"), 20) or "scene"
        if node_type not in NODE_TYPES:
            raise ChangeError(f"不支援的節點類型「{node_type}」。")
        status = _text(change.get("status"), 20) or "draft"
        if status not in STATUSES:
            raise ChangeError(f"不支援的狀態「{status}」。")
        anchor_ref = change.get("after") or pending_anchor.get(key)
        anchor = None
        if anchor_ref:
            try:
                anchor = state.node(anchor_ref, field_name="after")
            except ChangeError:
                if change.get("after"):
                    raise
        chapter = state.chapter(change.get("chapter")) if change.get("chapter") else None
        if chapter is None:
            if anchor:
                chapter_id = state.nodes[anchor]["chapter_id"]
            elif state.chapters:
                chapter_id = state.chapters[-1]["id"]
            else:
                raise ChangeError("專案沒有章節，請指定 chapter。")
        else:
            chapter_id = chapter["id"]
        names = _names(change.get("characters"))
        location = _text(change.get("location"), 120)
        check_people(names, location)
        node_id = f"new:{key}"
        node = {
            "id": node_id, "readable_id": f"NEW:{key}", "chapter_id": chapter_id, "node_type": node_type,
            "title": _text(change.get("title"), 200) or key, "summary": _text(change.get("summary"), 4000),
            "purpose": _text(change.get("purpose"), 2000), "status": status, "time": _text(change.get("time"), 120),
            "condition_expression": _text(change.get("condition"), 500),
            "developer_notes": "\n".join(part for part in [_text(change.get("notes"), 4000), _agent_marker(state.graph)] if part),
            "characters": "、".join(names), "character_names": names, "location": location,
            "position_x": 0, "position_y": 0,
        }
        state.nodes[node_id] = node
        state.graph["nodes"].append(node)
        state.new_keys[key] = node_id
        state.place(node, anchor, chapter_id)
        chapter_title = next((item["title"] for item in state.chapters if item["id"] == chapter_id), "")
        plan.operations.append({"op": "add_node", "id": node_id, "key": key, "node": {k: node[k] for k in (
            "chapter_id", "node_type", "title", "summary", "purpose", "status", "time", "condition_expression",
            "developer_notes", "character_names", "location", "position_x", "position_y")}})
        where = f"，接在 {state.label(anchor)} 後" if anchor else ""
        plan.descriptions.append(f"新增{TYPE_LABELS[node_type]}節點「{_short(node['title'], 24)}」（{chapter_title}{where}）")

    def update_node(change: dict[str, Any], index: int) -> None:
        node_id = state.node(change.get("node"))
        node = state.nodes[node_id]
        updates: dict[str, Any] = {}
        changed_labels: list[str] = []
        for agent_field, column in NODE_FIELDS.items():
            if agent_field not in change:
                continue
            limit = 4000 if agent_field in {"summary", "notes"} else 2000 if agent_field == "purpose" else 500 if agent_field == "condition" else 200
            value = _text(change[agent_field], limit)
            if agent_field == "type" and value not in NODE_TYPES:
                raise ChangeError(f"不支援的節點類型「{value}」。")
            if agent_field == "status" and value not in STATUSES:
                raise ChangeError(f"不支援的狀態「{value}」。")
            if agent_field == "title" and not value:
                raise ChangeError("標題不可空白。")
            if node.get(column) != value:
                updates[column] = value
                changed_labels.append(FIELD_LABELS[agent_field] if agent_field != "title" else f"標題「{_short(node['title'])}」→「{_short(value)}」")
        if "characters" in change:
            names = _names(change["characters"])
            if "、".join(names) != node.get("characters", ""):
                updates["character_names"] = names
                changed_labels.append(FIELD_LABELS["characters"])
                check_people(names, "")
        if "location" in change:
            location = _text(change["location"], 120)
            if location != node.get("location", ""):
                updates["location"] = location
                changed_labels.append(FIELD_LABELS["location"])
                check_people([], location)
        if "chapter" in change:
            chapter = state.chapter(change["chapter"])
            if chapter and chapter["id"] != node["chapter_id"]:
                updates["chapter_id"] = chapter["id"]
                changed_labels.append(f"移到章節「{chapter['title']}」")
        if not updates:
            plan.warnings.append(f"第 {index} 項沒有實際變更：{state.label(node_id)}")
            return
        label = state.label(node_id)
        for column, value in updates.items():
            if column == "character_names":
                node["characters"] = "、".join(value)
            else:
                node[column] = value
        plan.operations.append({"op": "update_node", "id": node_id, "updates": updates})
        plan.descriptions.append(f"修改 {label}：{'、'.join(changed_labels)}")

    def delete_node(change: dict[str, Any], index: int) -> None:
        node_id = state.node(change.get("node"))
        label = state.label(node_id)
        stats = state.content.get(node_id, {})
        if stats.get("attachments"):
            raise ChangeError(f"{label} 有附件檔案，請由使用者在敘事工坊中手動刪除。")
        details = [f"正文 {stats['document_chars']} 字" if stats.get("document_chars") else "", f"腳本 {stats['scripts']} 行" if stats.get("scripts") else ""]
        details = [item for item in details if item]
        if details:
            plan.warnings.append(f"刪除 {label} 會一併移除{'、'.join(details)}（可從備份復原）。")
        del state.nodes[node_id]
        state.graph["nodes"] = [node for node in state.graph["nodes"] if node["id"] != node_id]
        removed = [edge for edge in state.graph["edges"] if node_id in {edge["source_node_id"], edge["target_node_id"]}]
        state.graph["edges"] = [edge for edge in state.graph["edges"] if edge not in removed]
        state.graph["variable_effects"] = [effect for effect in state.graph["variable_effects"] if effect["node_id"] != node_id]
        state.new_keys = {key: value for key, value in state.new_keys.items() if value != node_id}
        plan.operations.append({"op": "delete_node", "id": node_id})
        plan.descriptions.append(f"刪除 {label}{f'與 {len(removed)} 條相連的連線' if removed else ''}")

    def edge_fields(change: dict[str, Any], default_type: str) -> dict[str, str]:
        condition = _text(change.get("condition"), 500)
        edge_type = _text(change.get("type"), 20) or ("condition" if condition else default_type)
        if edge_type not in EDGE_TYPES:
            raise ChangeError(f"不支援的連線類型「{edge_type}」。")
        return {"label": _text(change.get("label"), 200), "edge_type": edge_type, "condition_expression": condition}

    def add_edge(change: dict[str, Any], index: int) -> None:
        source, target = state.node(change.get("from"), field_name="from"), state.node(change.get("to"), field_name="to")
        if source == target:
            raise ChangeError("連線不能指向自己。")
        values = edge_fields(change, "normal")
        if state.edges_between(source, target, values["label"]):
            raise ChangeError(f"{state.label(source)} → {state.label(target)} 已有相同標籤的連線。")
        edge_id = f"new-edge:{index}"
        state.graph["edges"].append({"id": edge_id, "source_node_id": source, "target_node_id": target, **values})
        plan.operations.append({"op": "add_edge", "id": edge_id, "source": source, "target": target, **values})
        extra = f"「{values['label']}」" if values["label"] else ""
        condition = f"（條件 {values['condition_expression']}）" if values["condition_expression"] else ""
        plan.descriptions.append(f"新增連線 {state.label(source)} →{extra} {state.label(target)}{condition}")

    def find_edge(change: dict[str, Any]) -> dict[str, Any]:
        source, target = state.node(change.get("from"), field_name="from"), state.node(change.get("to"), field_name="to")
        found = state.edges_between(source, target, change.get("match_label") if "match_label" in change else None)
        if not found:
            raise ChangeError(f"找不到連線 {state.label(source)} → {state.label(target)}。")
        if len(found) > 1:
            raise ChangeError(f"{state.label(source)} → {state.label(target)} 有多條連線，請用 match_label 指定。")
        return found[0]

    def update_edge(change: dict[str, Any], index: int) -> None:
        edge = find_edge(change)
        updates: dict[str, str] = {}
        if "new_to" in change:
            target = state.node(change["new_to"], field_name="new_to")
            if target == edge["source_node_id"]:
                raise ChangeError("連線不能指向自己。")
            if target != edge["target_node_id"]:
                updates["target_node_id"] = target
        if "label" in change:
            updates["label"] = _text(change["label"], 200)
        if "condition" in change:
            updates["condition_expression"] = _text(change["condition"], 500)
        if "type" in change:
            edge_type = _text(change["type"], 20)
            if edge_type not in EDGE_TYPES:
                raise ChangeError(f"不支援的連線類型「{edge_type}」。")
            updates["edge_type"] = edge_type
        elif updates.get("condition_expression") and edge["edge_type"] == "normal":
            updates["edge_type"] = "condition"
        updates = {key: value for key, value in updates.items() if edge.get(key) != value}
        if not updates:
            plan.warnings.append(f"第 {index} 項沒有實際變更。")
            return
        before = f"{state.label(edge['source_node_id'])} → {state.label(edge['target_node_id'])}"
        edge.update(updates)
        plan.operations.append({"op": "update_edge", "id": edge["id"], "updates": updates})
        parts = []
        if "target_node_id" in updates:
            parts.append(f"改接到 {state.label(updates['target_node_id'])}")
        if "label" in updates:
            parts.append(f"標籤「{updates['label']}」")
        if "condition_expression" in updates:
            parts.append(f"條件「{updates['condition_expression']}」" if updates["condition_expression"] else "移除條件")
        if "edge_type" in updates:
            parts.append(f"類型 {updates['edge_type']}")
        plan.descriptions.append(f"修改連線 {before}：{'、'.join(parts)}")

    def delete_edge(change: dict[str, Any], index: int) -> None:
        edge = find_edge(change)
        state.graph["edges"] = [item for item in state.graph["edges"] if item is not edge]
        plan.operations.append({"op": "delete_edge", "id": edge["id"]})
        plan.descriptions.append(f"刪除連線 {state.label(edge['source_node_id'])} → {state.label(edge['target_node_id'])}")

    def add_variable(change: dict[str, Any], index: int) -> None:
        name = _text(change.get("name"), 80)
        if not name:
            raise ChangeError("add_variable 需要 name。")
        if name in state.variables:
            plan.warnings.append(f"變數 {name} 已存在，沿用現有設定。")
            return
        data_type = _text(change.get("type"), 20) or "boolean"
        if data_type not in VARIABLE_TYPES:
            raise ChangeError(f"不支援的變數類型「{data_type}」。")
        default = {"boolean": "false", "integer": "0", "string": ""}[data_type]
        variable = {"id": f"new-var:{name}", "name": name, "data_type": data_type,
                    "initial_value": _text(change.get("initial"), 200) if change.get("initial") is not None else default,
                    "description": _text(change.get("description"), 1000)}
        state.variables[name] = variable
        state.graph["variables"].append(variable)
        plan.operations.append({"op": "add_variable", "variable": variable})
        plan.descriptions.append(f"新增變數 {name}（{data_type}，初始 {variable['initial_value'] or '空字串'}）")

    def set_effects(change: dict[str, Any], index: int) -> None:
        node_id = state.node(change.get("node"))
        raw = change.get("effects")
        if not isinstance(raw, list):
            raise ChangeError("set_effects 需要 effects 陣列（空陣列代表清除）。")
        effects = []
        for order, effect in enumerate(raw[:40], start=1):
            if not isinstance(effect, dict):
                raise ChangeError("effects 的每一項都必須是物件。")
            name = _text(effect.get("variable"), 80)
            if name not in state.variables:
                raise ChangeError(f"變數「{name}」不存在，請先 add_variable。")
            operation = _text(effect.get("operation"), 20) or "set"
            timing = _text(effect.get("timing"), 10) or "exit"
            if operation not in OPERATIONS or timing not in {"enter", "exit"}:
                raise ChangeError("effects 的 operation 或 timing 不正確。")
            effects.append({"variable": name, "variable_id": state.variables[name]["id"], "operation": operation,
                            "value": "" if operation == "toggle" else _text(effect.get("value"), 200), "timing": timing, "sort_order": order})
        state.graph["variable_effects"] = [effect for effect in state.graph["variable_effects"] if effect["node_id"] != node_id] + [
            {"node_id": node_id, **effect} for effect in effects]
        plan.operations.append({"op": "set_effects", "id": node_id, "effects": effects})
        summary = "、".join(f"{'進入' if item['timing'] == 'enter' else '完成'}時 {item['variable']} {item['operation']} {item['value']}".strip() for item in effects) or "清除全部旗標效果"
        plan.descriptions.append(f"設定 {state.label(node_id)} 的旗標：{summary}")

    handlers.update({
        "add_node": add_node, "update_node": update_node, "delete_node": delete_node, "add_edge": add_edge,
        "update_edge": update_edge, "delete_edge": delete_edge, "add_variable": add_variable, "set_effects": set_effects,
    })
    for index, change in enumerate(changes, start=1):
        if not isinstance(change, dict):
            raise ChangeError(f"第 {index} 項必須是物件。")
        handler = handlers.get(_text(change.get("op"), 30))
        if not handler:
            raise ChangeError(f"第 {index} 項的 op 不支援：{change.get('op')}。可用：{'、'.join(handlers)}")
        try:
            handler(change, index)
        except ChangeError as exc:
            raise ChangeError(f"第 {index} 項（{change.get('op')}）：{exc}") from exc
    plan.warnings = list(dict.fromkeys(plan.warnings))
    plan.graph = state.graph
    return plan
