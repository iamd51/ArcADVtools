"""Model Context Protocol (MCP) server for 敘事工坊.

A dependency-free JSON-RPC implementation of the MCP tools, prompts and resources capabilities. It is
served over Streamable HTTP at ``/mcp`` by ``main.py`` (JSON responses, no server-initiated streams), and
``backend/mcp_stdio.py`` bridges stdio-only clients to the same endpoint.

AI agents never write node by node: they send a whole route plan to ``preview_import``, the user or
agent reviews the preview, and ``commit_import`` writes it through the same validated, backed-up,
single-transaction path as the in-app importer.
"""
from __future__ import annotations

import json
import time
import uuid
from collections import OrderedDict
from typing import Any, Callable

SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PREVIEW_TTL_SECONDS = 60 * 60
MAX_PREVIEWS = 20
NODE_TYPES = ["scene", "choice", "condition", "battle", "minigame", "cutscene", "junction", "ending", "note"]
EDGE_TYPES = ["normal", "condition", "choice", "reference"]

GUIDE = """# 敘事工坊（ArcADVtools）路線圖寫法

敘事工坊是遊戲劇情路線圖編輯器。一個專案有多個章節（chapter），章節裡有節點（node），節點之間以連線（edge）表示劇情流程。

## 節點類型（node type）
- scene 普通劇情（SC）：對話、探索與敘事段落，最常用。
- choice 玩家選項（CH）：玩家在這裡做選擇；每個選項是一條帶 label 的連線。
- condition 條件判定（IF）：依旗標自動分流；在節點 condition 寫條件，出口連線 label 用「是」「否」。
- battle 戰鬥／關卡（BT）、minigame 小遊戲／互動（MG）、cutscene 過場演出（CS）。
- junction 流程匯合（JN）：多條支線匯合的轉接點。
- ending 結局（ED）：路線終點，沒有出口。
- note 設計備註（NT）：不參與流程，只是工作註記。

## 連線類型（edge type）
- normal 一般流程（預設）。
- condition 條件分支：連線上的 condition 不成立時不能走。
- choice 選項分支。
- reference 關聯／待確認：只是提示兩個節點有關，不算劇情流程，流程檢查與試玩都會忽略。

## 條件語法（condition）
變數名稱、數字、"字串"、true／false，比較用 == != > < >= <=，組合用 and／or／not（或 && || !）與括號。
例：`has_key == true`、`affection_yui >= 3 and not cursed`、`route == "mountain"`。
條件引用的變數必須存在於專案，或在 plan.variables 中宣告。

## 旗標（variables 與 effects）
- 變數類型：boolean（初始 false）、integer（初始 0）、string。
- 節點 effects：{variable, operation, value, timing}；operation 為 set／toggle／add／subtract，timing 為 enter（進入節點時）或 exit（完成節點時，預設）。
- 玩家選項的結果通常寫成「目標節點 enter 時 set 旗標」，後面的條件判定再讀取它。

## 建議流程
1. get_project_overview：了解章節、角色、地點與既有變數，沿用既有名稱。
2. 把大綱整理成 plan（見 preview_import 的說明），每章一個 chapter；節點 key 在整份 plan 內唯一，可跨章連線。
3. preview_import：檢查預覽與問題（缺少的角色、死路、未定義變數）並修正後重新預覽。
4. 向使用者摘要預覽內容並取得同意，再 commit_import。
5. 要修改既有的路線圖（插入選項、改內容、改接線、調整旗標、刪除節點）時，用 preview_changes 送出一批變更，確認後 apply_changes。
6. 寫入後用 validate_flow 檢查結構，再用 explore_routes 實際走遍所有選項與旗標組合：確認每個結局都到得了、沒有永遠選不到的選項或卡住的死路；
   需要重現某條路線時用 simulate_route。發現問題就用 preview_changes 提出修正。
7. 向使用者回報結果與需要人工決定的地方。不要擅自改寫或刪減大綱中已定案的內容；資訊不足時用 note 節點標示待確認。
"""

SERVER_INSTRUCTIONS = (
    "敘事工坊（ArcADVtools）遊戲劇情路線圖。先呼叫 get_project_overview；要從大綱建立路線圖時，把整份大綱整理成一份 plan，"
    "用 preview_import 預覽、修正問題、取得使用者同意後再 commit_import。要修改既有節點與連線時，用 get_node／get_route 了解現況，"
    "再以 preview_changes 預覽一批變更、經同意後 apply_changes。寫入後用 explore_routes／simulate_route 以試玩引擎驗證路線與旗標。每次寫入前都會自動備份，使用者可一鍵復原。完整寫法見資源 arcadvtools://guide。"
)


class ToolError(Exception):
    """An error the agent should see as a tool result (isError), not a protocol failure."""


class McpServer:
    def __init__(self, backend: Any) -> None:
        # ``backend`` is the main module; looked up lazily so active-project changes are always respected.
        self.backend = backend
        self.previews: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.tools: dict[str, dict[str, Any]] = {}
        self._register_tools()

    # ------------------------------------------------------------------ JSON-RPC dispatch
    def handle(self, message: Any, mode: str) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            if isinstance(message, dict) and "id" in message and ("result" in message or "error" in message):
                return None  # A response to a server request; we never send any.
            return self._error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request")
        method = message["method"]
        request_id = message.get("id")
        is_notification = "id" not in message
        params = message.get("params") or {}
        try:
            result = self._dispatch(method, params, mode)
        except _RpcError as exc:
            return None if is_notification else self._error(request_id, exc.code, exc.message)
        except Exception as exc:  # pragma: no cover - defensive
            return None if is_notification else self._error(request_id, -32603, f"Internal error: {exc}")
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, method: str, params: dict[str, Any], mode: str) -> dict[str, Any]:
        if method == "initialize":
            requested = str(params.get("protocolVersion") or "")
            version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
            return {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}, "resources": {"listChanged": False}},
                "serverInfo": {"name": "arcadvtools", "title": "敘事工坊 ArcADVtools", "version": self.backend.APP_VERSION},
                "instructions": SERVER_INSTRUCTIONS if mode != "off" else "敘事工坊的 AI 代理連線目前已關閉，請使用者在敘事工坊「設定 → AI 代理連線」開啟。",
            }
        if method.startswith("notifications/"):
            return {}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [self._tool_listing(name, tool) for name, tool in self.tools.items() if self._allowed(tool, mode)]}
        if method == "tools/call":
            return self._call_tool(str(params.get("name") or ""), params.get("arguments") or {}, mode)
        if method == "prompts/list":
            return {"prompts": [{
                "name": "build_route_from_outline", "title": "從大綱建立路線圖",
                "description": "把劇情大綱整理成敘事工坊路線圖，預覽後寫入。",
                "arguments": [{"name": "outline", "description": "大綱內容（也可以之後再提供檔案）", "required": False}],
            }]}
        if method == "prompts/get":
            if params.get("name") != "build_route_from_outline":
                raise _RpcError(-32602, "Unknown prompt")
            outline = str((params.get("arguments") or {}).get("outline") or "").strip()
            text = (
                "請把以下劇情大綱建立成敘事工坊的路線圖。先呼叫 get_project_overview 了解現有角色與變數；"
                "依大綱整理章節、劇情節點、玩家選項、條件判定、戰鬥與結局，選項帶來的結果用旗標記錄；"
                "用 preview_import 預覽並修正問題，向我摘要後等我同意再 commit_import，最後執行 validate_flow 回報結果。"
                "不要改寫已定案的內容，資訊不足處用 note 節點標示待確認。\n\n" + GUIDE
            )
            if outline:
                text += "\n\n---\n大綱：\n" + outline
            return {"description": "從大綱建立路線圖", "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
        if method == "resources/list":
            return {"resources": [{"uri": "arcadvtools://guide", "name": "guide", "title": "路線圖寫法說明", "mimeType": "text/markdown"}]}
        if method == "resources/templates/list":
            return {"resourceTemplates": []}
        if method == "resources/read":
            if params.get("uri") != "arcadvtools://guide":
                raise _RpcError(-32602, "Unknown resource")
            return {"contents": [{"uri": "arcadvtools://guide", "mimeType": "text/markdown", "text": GUIDE}]}
        raise _RpcError(-32601, f"Method not found: {method}")

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    @staticmethod
    def _allowed(tool: dict[str, Any], mode: str) -> bool:
        return mode == "write" or (mode == "read" and tool["read_only"])

    @staticmethod
    def _tool_listing(name: str, tool: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": name, "title": tool["title"], "description": tool["description"], "inputSchema": tool["schema"],
            "annotations": {"title": tool["title"], "readOnlyHint": tool["read_only"], "destructiveHint": False, "idempotentHint": tool["read_only"], "openWorldHint": False},
        }

    def _call_tool(self, name: str, arguments: Any, mode: str) -> dict[str, Any]:
        tool = self.tools.get(name)
        if not tool:
            raise _RpcError(-32602, f"Unknown tool: {name}")
        if mode == "off":
            return _text_result("敘事工坊的 AI 代理連線目前已關閉。請使用者在敘事工坊「設定 → AI 代理連線」選擇「只能查詢」或「可以修改」。", error=True)
        if not self._allowed(tool, mode):
            return _text_result("目前只允許查詢。若要讓 AI 代理寫入路線圖，請使用者在敘事工坊「設定 → AI 代理連線」改為「可以修改」。", error=True)
        if self.backend.PROJECT_SAFE_MODE:
            return _text_result("目前專案資料庫未通過安全檢查，敘事工坊處於唯讀復原模式，暫時無法使用。", error=True)
        if not isinstance(arguments, dict):
            return _text_result("arguments must be an object", error=True)
        try:
            payload = tool["handler"](arguments)
        except ToolError as exc:
            return _text_result(str(exc), error=True)
        except self.backend.HTTPException as exc:
            return _text_result(str(exc.detail), error=True)
        return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=1)}], "structuredContent": payload, "isError": False}

    # ------------------------------------------------------------------ helpers
    def _project_id(self) -> str:
        return self.backend.ACTIVE_PROJECT_ID

    def _graph(self) -> dict[str, Any]:
        with self.backend.SessionLocal() as session:
            return self.backend.graph_data(session, self._project_id())

    @staticmethod
    def _find_node(graph: dict[str, Any], reference: str) -> dict[str, Any]:
        reference = str(reference or "").strip()
        for node in graph["nodes"]:
            if node["id"] == reference or node["readable_id"].lower() == reference.lower():
                return node
        matches = [node for node in graph["nodes"] if node["title"] == reference]
        if len(matches) == 1:
            return matches[0]
        raise ToolError(f"找不到節點「{reference}」。請使用 readable_id（例如 SC001）或 id。")

    def _remember_preview(self, payload: dict[str, Any]) -> str:
        now = time.time()
        for key in [key for key, value in self.previews.items() if now - value["created"] > PREVIEW_TTL_SECONDS]:
            self.previews.pop(key, None)
        while len(self.previews) >= MAX_PREVIEWS:
            self.previews.popitem(last=False)
        preview_id = f"preview-{uuid.uuid4().hex[:12]}"
        self.previews[preview_id] = {"created": now, "payload": payload, "project_id": self._project_id()}
        return preview_id

    # ------------------------------------------------------------------ tools
    def _register_tools(self) -> None:
        def tool(name: str, title: str, description: str, schema: dict[str, Any], read_only: bool) -> Callable[[Callable[[dict[str, Any]], dict[str, Any]]], Callable[[dict[str, Any]], dict[str, Any]]]:
            def decorator(handler: Callable[[dict[str, Any]], dict[str, Any]]) -> Callable[[dict[str, Any]], dict[str, Any]]:
                self.tools[name] = {"title": title, "description": description, "schema": {"type": "object", **schema}, "read_only": read_only, "handler": handler}
                return handler
            return decorator

        @tool("get_project_overview", "專案總覽",
              "取得目前開啟的專案：章節、節點數、角色、地點、變數（旗標）與寫法規則。建立路線圖前先呼叫，沿用既有的角色與變數名稱。",
              {"properties": {}, "additionalProperties": False}, True)
        def get_project_overview(_: dict[str, Any]) -> dict[str, Any]:
            graph = self._graph()
            counts: dict[str, int] = {}
            for node in graph["nodes"]:
                counts[node["chapter_id"]] = counts.get(node["chapter_id"], 0) + 1
            return {
                "project": {"id": graph["project"]["id"], "name": graph["project"]["name"]},
                "totals": {"chapters": len(graph["chapters"]), "nodes": len(graph["nodes"]), "edges": len(graph["edges"])},
                "chapters": [{"id": chapter["id"], "title": chapter["title"], "nodes": counts.get(chapter["id"], 0)} for chapter in graph["chapters"]],
                "characters": [{"name": item["name"], "role": item.get("role", ""), "usage": item.get("usage_count", 0)} for item in graph.get("characters", [])],
                "locations": [item["name"] for item in graph.get("locations", [])],
                "variables": [{"name": item["name"], "type": item["data_type"], "initial": item["initial_value"], "description": item.get("description", "")} for item in graph["variables"]],
                "node_types": {key: self.backend.NODE_TYPE_LABELS[key] for key in NODE_TYPES},
                "edge_types": self.backend.EDGE_TYPE_LABELS,
                "guide": "完整寫法請讀資源 arcadvtools://guide，或參考 preview_import 的說明。",
            }

        @tool("get_route", "讀取路線圖",
              "取得路線圖的節點與連線（精簡版）。可用 chapter 指定章節名稱或 id；include_summaries 為 true 時附上摘要。",
              {"properties": {"chapter": {"type": "string", "description": "章節名稱或 id（省略時為全部）"},
                              "include_summaries": {"type": "boolean", "default": False}}, "additionalProperties": False}, True)
        def get_route(arguments: dict[str, Any]) -> dict[str, Any]:
            graph = self._graph()
            chapter_filter = str(arguments.get("chapter") or "").strip()
            chapters = {chapter["id"]: chapter["title"] for chapter in graph["chapters"]}
            if chapter_filter:
                wanted = {chapter_id for chapter_id, title in chapters.items() if chapter_filter in {chapter_id, title}}
                if not wanted:
                    raise ToolError(f"找不到章節「{chapter_filter}」。可用章節：{'、'.join(chapters.values())}")
            else:
                wanted = set(chapters)
            readable = {node["id"]: node["readable_id"] for node in graph["nodes"]}
            nodes = [node for node in graph["nodes"] if node["chapter_id"] in wanted]
            ids = {node["id"] for node in nodes}
            summaries = bool(arguments.get("include_summaries"))
            return {
                "nodes": [{
                    "id": readable[node["id"]], "type": node["node_type"], "title": node["title"], "chapter": chapters.get(node["chapter_id"], ""),
                    **({"summary": node["summary"][:400]} if summaries and node["summary"] else {}),
                    **({"condition": node["condition_expression"]} if node.get("condition_expression") else {}),
                } for node in nodes],
                "edges": [{
                    "from": readable.get(edge["source_node_id"], "?"), "to": readable.get(edge["target_node_id"], "?"), "type": edge["edge_type"],
                    **({"label": edge["label"]} if edge["label"] else {}), **({"condition": edge["condition_expression"]} if edge["condition_expression"] else {}),
                } for edge in graph["edges"] if edge["source_node_id"] in ids or edge["target_node_id"] in ids],
            }

        @tool("get_node", "讀取節點",
              "讀取單一節點的完整內容：屬性、摘要、正文、開發腳本、旗標效果與前後連線。node 可填 readable_id（例如 SC001）、id 或唯一的標題。",
              {"properties": {"node": {"type": "string"}}, "required": ["node"], "additionalProperties": False}, True)
        def get_node(arguments: dict[str, Any]) -> dict[str, Any]:
            graph = self._graph()
            node = self._find_node(graph, arguments.get("node", ""))
            backend = self.backend
            readable = {item["id"]: item["readable_id"] for item in graph["nodes"]}
            variables = {item["id"]: item["name"] for item in graph["variables"]}
            with backend.SessionLocal() as session:
                document = session.get(backend.NodeDocument, node["id"])
                scripts = session.scalars(backend.select(backend.ScriptBlock).where(backend.ScriptBlock.node_id == node["id"]).order_by(backend.ScriptBlock.sort_order)).all()
                script_rows = [{"type": block.block_type, "speaker": block.speaker, "text": block.text} for block in scripts]
            chapter = next((item["title"] for item in graph["chapters"] if item["id"] == node["chapter_id"]), "")
            return {
                "id": node["readable_id"], "internal_id": node["id"], "type": node["node_type"], "title": node["title"], "chapter": chapter,
                "status": node["status"], "summary": node["summary"], "purpose": node["purpose"], "characters": node["characters"],
                "location": node["location"], "time": node["time"], "condition": node["condition_expression"], "developer_notes": node["developer_notes"],
                "document": (document.plain_text if document else "")[:12000], "scripts": script_rows[:200],
                "effects": [{"variable": variables.get(effect["variable_id"], "?"), "operation": effect["operation"], "value": effect["value"], "timing": effect["timing"]}
                            for effect in graph["variable_effects"] if effect["node_id"] == node["id"]],
                "incoming": [{"from": readable.get(edge["source_node_id"], "?"), "label": edge["label"], "type": edge["edge_type"], "condition": edge["condition_expression"]}
                             for edge in graph["edges"] if edge["target_node_id"] == node["id"]],
                "outgoing": [{"to": readable.get(edge["target_node_id"], "?"), "label": edge["label"], "type": edge["edge_type"], "condition": edge["condition_expression"]}
                             for edge in graph["edges"] if edge["source_node_id"] == node["id"]],
            }

        @tool("search", "搜尋專案",
              "全專案搜尋節點、正文、開發腳本、角色、地點、變數與素材。",
              {"properties": {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 30}},
               "required": ["query"], "additionalProperties": False}, True)
        def search(arguments: dict[str, Any]) -> dict[str, Any]:
            query = str(arguments.get("query") or "").strip()
            if not query:
                raise ToolError("query 不可空白")
            result = self.backend.search_project(self._project_id(), query, int(arguments.get("limit") or 30))
            return {"query": query, "results": [{key: item.get(key) for key in ("kind", "title", "subtitle", "excerpt")} for item in result["results"]]}

        @tool("validate_flow", "流程檢查",
              "檢查整個專案的流程：孤立節點、死路、失效跳轉、無法到達的結局、循環、未定義變數與編號重複。",
              {"properties": {}, "additionalProperties": False}, True)
        def validate_flow(_: dict[str, Any]) -> dict[str, Any]:
            graph = self._graph()
            return {"issues": self._readable_issues(graph, self.backend.project_issues(graph))}

        @tool("preview_import", "預覽匯入",
              "預覽要新增的路線圖，不會寫入。二擇一：\n"
              "1. plan：你整理好的結構化路線圖（建議）。chapters[].nodes[] 每個節點需要唯一的 key（整份 plan 內唯一）、title、type；"
              "edges 用 from／to 指向 key，可以跨章。choice 節點的每個選項是一條帶 label 的連線；condition 節點在 condition 寫條件，出口 label 用「是」「否」。"
              "選擇的結果用旗標：在 variables 宣告，再於節點 effects 設定。characters 填角色名稱，會連到同名角色卡。\n"
              "2. text：直接傳章節大綱（## 章、### 節）或 Mermaid 流程圖文字，由敘事工坊解析。\n"
              "回傳 preview_id、將建立的內容與問題清單；修正後可重新預覽，確認後用 commit_import 寫入。",
              {"properties": {
                  "plan": {
                      "type": "object",
                      "properties": {
                          "chapters": {"type": "array", "items": {
                              "type": "object", "required": ["title", "nodes"],
                              "properties": {
                                  "title": {"type": "string"}, "summary": {"type": "string"},
                                  "direction": {"type": "string", "enum": ["RIGHT", "DOWN"], "default": "RIGHT"},
                                  "nodes": {"type": "array", "items": {
                                      "type": "object", "required": ["key", "title"],
                                      "properties": {
                                          "key": {"type": "string", "description": "整份 plan 內唯一的代號，例如 c1_s1"},
                                          "title": {"type": "string"}, "type": {"type": "string", "enum": NODE_TYPES, "default": "scene"},
                                          "summary": {"type": "string"}, "purpose": {"type": "string"},
                                          "characters": {"type": "array", "items": {"type": "string"}},
                                          "location": {"type": "string"}, "time": {"type": "string"},
                                          "condition": {"type": "string", "description": "condition 節點的判斷式"},
                                          "notes": {"type": "string", "description": "開發備註"},
                                          "effects": {"type": "array", "items": {
                                              "type": "object", "required": ["variable"],
                                              "properties": {
                                                  "variable": {"type": "string"}, "operation": {"type": "string", "enum": ["set", "toggle", "add", "subtract"], "default": "set"},
                                                  "value": {"type": ["string", "number", "boolean"]}, "timing": {"type": "string", "enum": ["enter", "exit"], "default": "exit"},
                                              }}},
                                      }}},
                                  "edges": {"type": "array", "items": {
                                      "type": "object", "required": ["from", "to"],
                                      "properties": {
                                          "from": {"type": "string"}, "to": {"type": "string"}, "label": {"type": "string"},
                                          "type": {"type": "string", "enum": EDGE_TYPES}, "condition": {"type": "string"},
                                      }}},
                              }}},
                          "variables": {"type": "array", "items": {
                              "type": "object", "required": ["name"],
                              "properties": {"name": {"type": "string"}, "type": {"type": "string", "enum": ["boolean", "integer", "string"], "default": "boolean"},
                                             "initial": {"type": ["string", "number", "boolean"]}, "description": {"type": "string"}}}},
                          "connect_chapters": {"type": "boolean", "description": "上一章最後一個節點自動連到下一章第一個節點", "default": False},
                      },
                      "required": ["chapters"],
                  },
                  "text": {"type": "string", "description": "章節大綱或 Mermaid 文字（與 plan 二擇一）"},
                  "format": {"type": "string", "enum": ["auto", "outline", "mermaid"], "default": "auto"},
              }, "additionalProperties": False}, True)
        def preview_import(arguments: dict[str, Any]) -> dict[str, Any]:
            backend = self.backend
            if isinstance(arguments.get("plan"), dict):
                payload = agent_plan_to_payload(arguments["plan"])
            elif str(arguments.get("text") or "").strip():
                try:
                    parsed = backend.parse_story_document(str(arguments["text"]), "匯入的劇情", str(arguments.get("format") or "auto"))
                except backend.MermaidParseError as exc:
                    raise ToolError(str(exc)) from exc
                payload = {**parsed, "create_missing_characters": True}
            else:
                raise ToolError("請提供 plan 或 text。")
            validated = backend.validated_import_plan(payload)
            return {"preview_id": self._remember_preview(payload), **self._describe_plan(validated, payload),
                    "next_step": "向使用者摘要以上內容並取得同意後，呼叫 commit_import(preview_id)。有問題時修正 plan 後重新 preview_import。"}

        @tool("commit_import", "寫入匯入",
              "把 preview_import 的結果寫入目前專案。只會新增章節，不修改既有內容；寫入前自動建立「匯入前保護」備份，"
              "敘事工坊畫面會立刻顯示新節點並提供復原。請先向使用者確認預覽內容。",
              {"properties": {
                  "preview_id": {"type": "string"},
                  "create_missing_characters": {"type": "boolean", "default": True, "description": "為找不到的角色名稱建立角色卡"},
                  "connect_chapters": {"type": "boolean", "description": "覆寫預覽時的章節首尾相接設定"},
              }, "required": ["preview_id"], "additionalProperties": False}, False)
        def commit_import(arguments: dict[str, Any]) -> dict[str, Any]:
            preview = self.previews.get(str(arguments.get("preview_id") or ""))
            if not preview or preview["payload"].get("kind") == "changes":
                raise ToolError("找不到這個 preview_id（可能已過期、程式重新啟動，或它是 preview_changes 的結果——那種請用 apply_changes），請重新呼叫 preview_import。")
            if preview["project_id"] != self._project_id():
                raise ToolError("敘事工坊已切換到其他專案，請重新呼叫 preview_import。")
            payload = dict(preview["payload"])
            payload["create_missing_characters"] = bool(arguments.get("create_missing_characters", payload.get("create_missing_characters", True)))
            if "connect_chapters" in arguments:
                payload["connect_chapters"] = bool(arguments["connect_chapters"])
            backend = self.backend
            result = backend.commit_story_import(self._project_id(), payload)
            self.previews.pop(str(arguments.get("preview_id")), None)
            graph = self._graph()
            created = set(result["node_ids"])
            readable = [node["readable_id"] for node in graph["nodes"] if node["id"] in created]
            issues = [issue for issue in self._readable_issues(graph, backend.project_issues(graph)) if issue.get("node") in set(readable)]
            summary = f"AI 代理新增了 {len(result['chapter_ids'])} 個章節、{len(result['node_ids'])} 個節點、{result['edge_count']} 條連線"
            backend.record_agent_event("import", summary, result)
            return {
                "summary": summary, "created_node_ids": readable, "created_characters": len(result["character_ids"]),
                "created_variables": len(result.get("variable_ids", [])), "backup_id": result["backup_id"],
                "issues_in_new_nodes": issues,
                "note": "敘事工坊已顯示新節點，使用者可以在畫面上一鍵復原，或在備份中心還原「匯入前保護」備份。",
            }

        change_item = {
            "type": "object", "required": ["op"],
            "properties": {
                "op": {"type": "string", "enum": ["add_node", "update_node", "delete_node", "add_edge", "update_edge", "delete_edge", "set_effects", "add_variable"]},
                "node": {"type": "string", "description": "update_node／delete_node／set_effects 的目標：readable_id、id 或本批 add_node 的 key"},
                "key": {"type": "string", "description": "add_node：本批變更內唯一的代號"},
                "after": {"type": "string", "description": "add_node：放在這個節點旁邊"},
                "chapter": {"type": "string", "description": "add_node／update_node：章節名稱或 id"},
                "title": {"type": "string"}, "type": {"type": "string", "description": "節點類型或連線類型"},
                "summary": {"type": "string"}, "purpose": {"type": "string"}, "status": {"type": "string", "enum": ["draft", "in_progress", "review", "final"]},
                "characters": {"type": "array", "items": {"type": "string"}}, "location": {"type": "string"}, "time": {"type": "string"},
                "condition": {"type": "string"}, "notes": {"type": "string"},
                "from": {"type": "string"}, "to": {"type": "string"}, "new_to": {"type": "string", "description": "update_edge：改接到哪個節點"},
                "label": {"type": "string"}, "match_label": {"type": "string", "description": "兩節點間有多條連線時，用原標籤指定"},
                "effects": {"type": "array", "items": {"type": "object", "required": ["variable"], "properties": {
                    "variable": {"type": "string"}, "operation": {"type": "string", "enum": ["set", "toggle", "add", "subtract"]},
                    "value": {"type": ["string", "number", "boolean"]}, "timing": {"type": "string", "enum": ["enter", "exit"]}}}},
                "name": {"type": "string", "description": "add_variable：變數名稱"}, "initial": {"type": ["string", "number", "boolean"]},
                "description": {"type": "string"},
            },
        }

        @tool("preview_changes", "預覽修改",
              "預覽對既有路線圖的一批修改，不會寫入。changes 依序套用，後面的項目可以引用前面 add_node 的 key。可用 op：\n"
              "- add_node {key, title, type?, summary?, characters?, location?, time?, condition?, notes?, chapter?, after?}\n"
              "- update_node {node, 要改的欄位: title/type/summary/purpose/status/characters/location/time/condition/notes/chapter}\n"
              "- delete_node {node}（連同相連的連線、正文與腳本；有附件的節點不能刪）\n"
              "- add_edge {from, to, label?, type?, condition?}\n"
              "- update_edge {from, to, match_label?, new_to?, label?, type?, condition?}\n"
              "- delete_edge {from, to, match_label?}\n"
              "- set_effects {node, effects: [{variable, operation, value, timing}]}（取代該節點全部旗標效果；空陣列為清除）\n"
              "- add_variable {name, type, initial?, description?}\n"
              "例：把 SC010 後面改成兩個選項 → add_node {key:'ask', type:'choice', title:'要不要追上去？', after:'SC010'}、"
              "delete_edge {from:'SC010', to:'SC011'}、add_edge {from:'SC010', to:'ask'}、add_edge {from:'ask', to:'SC011', label:'追'}、"
              "add_node {key:'stay', title:'留在原地'}、add_edge {from:'ask', to:'stay', label:'不追'}。\n"
              "回傳 preview_id、變更清單、注意事項，以及這批修改會新增或解決的流程問題。向使用者說明後再 apply_changes。",
              {"properties": {"changes": {"type": "array", "items": change_item, "minItems": 1}}, "required": ["changes"], "additionalProperties": False}, True)
        def preview_changes(arguments: dict[str, Any]) -> dict[str, Any]:
            backend = self.backend
            result = backend.preview_agent_changes(self._project_id(), arguments.get("changes"))
            preview_id = self._remember_preview({"kind": "changes", "operations": result["operations"], "fingerprint": result["fingerprint"]})
            return {
                "preview_id": preview_id, "changes": result["changes"], "warnings": result["warnings"],
                "new_issues": result["new_issues"], "resolved_issues": result["resolved_issues"],
                "next_step": "向使用者說明以上修改並取得同意後，呼叫 apply_changes(preview_id)。若有新的流程問題，可修正 changes 後重新預覽。",
            }

        @tool("apply_changes", "套用修改",
              "把 preview_changes 的結果寫入專案。寫入前自動建立「AI 修改前保護」備份，修改過的節點都會留下「由 AI 代理修改」的版本紀錄；"
              "敘事工坊畫面會立即更新並提供一鍵復原。若專案在預覽後被人修改，會要求重新預覽。",
              {"properties": {"preview_id": {"type": "string"}}, "required": ["preview_id"], "additionalProperties": False}, False)
        def apply_changes(arguments: dict[str, Any]) -> dict[str, Any]:
            preview_id = str(arguments.get("preview_id") or "")
            preview = self.previews.get(preview_id)
            if not preview or preview["payload"].get("kind") != "changes":
                raise ToolError("找不到這個 preview_id（可能已過期、已套用或不是 preview_changes 的結果），請重新呼叫 preview_changes。")
            if preview["project_id"] != self._project_id():
                raise ToolError("敘事工坊已切換到其他專案，請重新呼叫 preview_changes。")
            backend = self.backend
            result = backend.apply_agent_changes(self._project_id(), preview["payload"]["operations"], preview["payload"]["fingerprint"])
            self.previews.pop(preview_id, None)
            graph = self._graph()
            readable = {node["id"]: node["readable_id"] for node in graph["nodes"]}
            created = [readable[node_id] for node_id in result["created_node_ids"] if node_id in readable]
            updated = [readable[node_id] for node_id in result["updated_node_ids"] if node_id in readable]
            parts = [f"新增 {len(created)} 個節點" if created else "", f"修改 {len(updated)} 個節點" if updated else "",
                     f"刪除 {len(result['deleted_nodes'])} 個節點" if result["deleted_nodes"] else "", f"調整 {result['edge_changes']} 條連線" if result["edge_changes"] else ""]
            summary = "AI 代理修改了路線圖：" + ("、".join(part for part in parts if part) or "更新旗標設定")
            backend.record_agent_event("edit", summary, {"node_ids": result["created_node_ids"] + result["updated_node_ids"], "backup_id": result["backup_id"]})
            touched = set(created) | set(updated)
            issues = [issue for issue in self._readable_issues(graph, backend.project_issues(graph)) if issue.get("node") in touched]
            return {"summary": summary, "created": created, "updated": updated, "deleted": result["deleted_nodes"],
                    "backup_id": result["backup_id"], "issues_in_changed_nodes": issues,
                    "note": "使用者可以在敘事工坊畫面上一鍵復原，或在備份中心還原「AI 修改前保護」備份。"}

        @tool("simulate_route", "試玩一條路線",
              "用與敘事工坊試玩模式相同的引擎走一條路線，回傳每一步的節點、旗標變化與停下的原因。"
              "choices 依序填每個岔路要選的項目：選項標籤（例如「是」「追上去」）、目標節點 readable_id，或第幾個選項（1 起算）。"
              "只有一個出口的節點會自動往下走。條件不成立的選項會停下並說明原因（除非 ignore_conditions 為 true）。",
              {"properties": {
                  "start": {"type": "string", "description": "起點節點（省略時為 SC001 或第一個沒有入口的節點）"},
                  "choices": {"type": "array", "items": {"type": ["string", "integer"]}},
                  "ignore_conditions": {"type": "boolean", "default": False},
                  "auto_continue": {"type": "boolean", "default": True, "description": "最後一個選擇之後是否繼續走過只有一個出口的節點"},
              }, "additionalProperties": False}, True)
        def simulate_route(arguments: dict[str, Any]) -> dict[str, Any]:
            return self.backend.run_playthrough(self._project_id(), {"kind": "simulate", **arguments})

        @tool("explore_routes", "驗證所有路線",
              "從起點自動走遍所有可選的分支與旗標組合（廣度優先），回報：到得了的結局與一條範例路線、到不了的結局、"
              "沒有出口的死路、從未走到的節點、在任何情況下都選不到的選項（通常是旗標設錯或設定時機太晚）、無法判斷的條件。"
              "提供 goal 時另外回傳到達該節點的最短路線。",
              {"properties": {
                  "start": {"type": "string"}, "goal": {"type": "string", "description": "想確認能否到達的節點"},
                  "max_states": {"type": "integer", "minimum": 10, "maximum": 20000, "default": 5000},
              }, "additionalProperties": False}, True)
        def explore_routes(arguments: dict[str, Any]) -> dict[str, Any]:
            result = self.backend.run_playthrough(self._project_id(), {"kind": "explore", **arguments})
            problems = len(result["endings_unreachable"]) + len(result["dead_ends"]) + len(result["choices_never_available"]) + len(result["unjudgeable_conditions"])
            result["summary"] = (
                f"走過 {result['states_explored']} 種狀態，到達 {len(result['endings_reached'])} 個結局"
                + (f"，發現 {problems} 個需要確認的地方" if problems else "，沒有發現問題")
                + ("（已達上限，結果可能不完整）" if result["truncated"] else "")
            )
            return result

    # ------------------------------------------------------------------ summaries
    @staticmethod
    def _readable_issues(graph: dict[str, Any], issues: list[dict[str, str]]) -> list[dict[str, str]]:
        readable = {node["id"]: node["readable_id"] for node in graph["nodes"]}
        return [{"code": issue["code"], "severity": issue["severity"], "message": issue["message"], **({"node": readable[issue["entity_id"]]} if issue.get("entity_id") in readable else {})} for issue in issues]

    def _describe_plan(self, validated: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        backend = self.backend
        graph = self._graph()
        known_characters = {item["name"] for item in graph.get("characters", [])}
        known_locations = {item["name"] for item in graph.get("locations", [])}
        known_variables = {item["name"] for item in graph["variables"]}
        declared = {item["name"] for item in validated["variables"]}
        names = [name for diagram in validated["diagrams"] for node in diagram["nodes"] for name in node["character_names"]]
        places = [node["location_name"] for diagram in validated["diagrams"] for node in diagram["nodes"] if node["location_name"]]
        effect_variables = {effect["variable"] for diagram in validated["diagrams"] for node in diagram["nodes"] for effect in node["effects"]}

        # Run the normal flow checks on the plan by itself, keyed by plan keys.
        nodes, edges = [], []
        for diagram in validated["diagrams"]:
            for node in diagram["nodes"]:
                nodes.append({"id": f"{diagram['index']}:{node['key']}", "readable_id": node["key"], "title": node["title"], "node_type": node["node_type"], "condition_expression": node["condition_expression"]})
            for edge in diagram["edges"]:
                edges.append({"id": "plan", "source_node_id": f"{diagram['index']}:{edge['source']}", "target_node_id": f"{diagram['index']}:{edge['target']}", "edge_type": edge["edge_type"], "condition_expression": edge["condition_expression"]})
        for link in validated["links"]:
            edges.append({"id": "plan", "source_node_id": f"{link['source_chapter']}:{link['source']}", "target_node_id": f"{link['target_chapter']}:{link['target']}", "edge_type": link["edge_type"], "condition_expression": link["condition_expression"]})
        if payload.get("connect_chapters"):
            for previous, following in zip(validated["diagrams"], validated["diagrams"][1:]):
                edges.append({"id": "plan", "source_node_id": f"{previous['index']}:{previous['nodes'][-1]['key']}", "target_node_id": f"{following['index']}:{following['nodes'][0]['key']}", "edge_type": "normal", "condition_expression": ""})
        variables = [{"id": name, "name": name} for name in known_variables | declared]
        effects = [{"variable_id": name} for name in effect_variables]
        first_nodes = {f"{diagram['index']}:{diagram['nodes'][0]['key']}" for diagram in validated["diagrams"]}
        flow_issues = [
            {"code": issue["code"], "severity": issue["severity"], "message": issue["message"]}
            for issue in backend.project_issues({"nodes": nodes, "edges": edges, "variables": variables, "variable_effects": effects})
            if issue["code"] in {"死路", "未定義變數", "孤立節點", "失效跳轉"} and not (issue["code"] == "孤立節點" and issue.get("entity_id") in first_nodes)
        ]
        return {
            "format": payload.get("format"),
            "will_create": {
                "chapters": [{"title": diagram["title"], "nodes": len(diagram["nodes"]), "edges": len(diagram["edges"])} for diagram in validated["diagrams"]],
                "cross_chapter_links": len(validated["links"]) + (max(0, len(validated["diagrams"]) - 1) if payload.get("connect_chapters") else 0),
                "new_variables": sorted(declared - known_variables),
            },
            "nodes": [{"chapter": diagram["title"], "key": node["key"], "type": node["node_type"], "title": node["title"]} for diagram in validated["diagrams"] for node in diagram["nodes"]][:400],
            "characters": {"linked": sorted(set(names) & known_characters), "missing": sorted(set(names) - known_characters, key=names.index)},
            "missing_locations": sorted(set(places) - known_locations),
            "undeclared_effect_variables": sorted(effect_variables - known_variables - declared),
            "flow_issues": flow_issues[:80],
        }


class _RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _text_result(text: str, *, error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": error}


def _value_text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else str(value)


def agent_plan_to_payload(plan: dict[str, Any]) -> dict[str, Any]:
    """Convert the agent-friendly plan (global keys, from/to edges) into the importer's chapter payload."""
    chapters = plan.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        raise ToolError("plan.chapters 至少要有一個章節。")
    owner: dict[str, int] = {}
    diagrams: list[dict[str, Any]] = []
    for index, chapter in enumerate(chapters):
        if not isinstance(chapter, dict):
            raise ToolError("chapters 的每一項都必須是物件。")
        nodes = []
        for node in chapter.get("nodes") or []:
            if not isinstance(node, dict):
                raise ToolError("nodes 的每一項都必須是物件。")
            key = str(node.get("key") or "").strip()
            if not key:
                raise ToolError(f"「{chapter.get('title', '')}」有節點缺少 key。")
            if key in owner:
                raise ToolError(f"節點 key「{key}」重複；key 必須在整份 plan 內唯一。")
            owner[key] = index
            nodes.append({
                "key": key, "title": node.get("title") or key, "node_type": node.get("type") or "scene",
                "summary": node.get("summary") or "", "purpose": node.get("purpose") or "",
                "developer_notes": "\n".join(part for part in [str(node.get("notes") or "").strip(), "由 AI 代理匯入"] if part),
                "condition_expression": node.get("condition") or "",
                "character_names": node.get("characters") or [], "location_name": node.get("location") or "", "time": node.get("time") or "",
                "effects": [{**effect, "value": _value_text(effect.get("value"))} if isinstance(effect, dict) else effect for effect in node.get("effects") or []],
            })
        diagrams.append({"title": chapter.get("title") or f"第 {index + 1} 章", "summary": chapter.get("summary") or "",
                         "direction": chapter.get("direction") or "RIGHT", "include": True, "nodes": nodes, "edges": []})
    links: list[dict[str, Any]] = []
    for index, chapter in enumerate(chapters):
        for edge in chapter.get("edges") or []:
            if not isinstance(edge, dict):
                raise ToolError("edges 的每一項都必須是物件。")
            source, target = str(edge.get("from") or ""), str(edge.get("to") or "")
            if source not in owner or target not in owner:
                missing = source if source not in owner else target
                raise ToolError(f"連線 {source} → {target} 指向不存在的節點 key「{missing}」。")
            condition = str(edge.get("condition") or "")
            edge_type = edge.get("type") or ("condition" if condition else "normal")
            item = {"source": source, "target": target, "label": edge.get("label") or "", "edge_type": edge_type, "condition_expression": condition}
            if owner[source] == owner[target]:
                diagrams[owner[source]]["edges"].append(item)
            else:
                links.append({**item, "source_chapter": owner[source], "target_chapter": owner[target]})
    variables = []
    for variable in plan.get("variables") or []:
        if not isinstance(variable, dict):
            raise ToolError("variables 的每一項都必須是物件。")
        variables.append({"name": variable.get("name"), "data_type": variable.get("type") or "boolean",
                          **({"initial_value": _value_text(variable["initial"])} if variable.get("initial") is not None else {}),
                          "description": variable.get("description") or ""})
    return {"format": "agent", "diagrams": diagrams, "links": links, "variables": variables,
            "connect_chapters": bool(plan.get("connect_chapters")), "create_missing_characters": True}
