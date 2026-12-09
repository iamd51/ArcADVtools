import io
import json

import pytest
from fastapi.testclient import TestClient

from backend import mcp_stdio
from backend.app import main as main_module
from backend.app.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000")
assert client.post("/api/projects/project-yumachi/open").status_code == 200
PROJECT = "project-yumachi"


def rpc(method, params=None, request_id=1, headers=None):
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}, headers=headers or {})
    return response


def call(name, arguments=None):
    body = rpc("tools/call", {"name": name, "arguments": arguments or {}}).json()
    assert "result" in body, body
    return body["result"]


@pytest.fixture
def mode():
    def set_mode(value):
        assert client.put("/api/mcp/settings", json={"mode": value}).status_code == 200
    yield set_mode
    set_mode("off")


def test_protocol_handshake_and_local_only_access(mode):
    initialize = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}).json()["result"]
    assert initialize["protocolVersion"] == "2025-06-18"
    assert initialize["serverInfo"]["name"] == "arcadvtools"
    assert set(initialize["capabilities"]) >= {"tools", "prompts", "resources"}
    assert rpc("initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-11-25"
    assert client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    assert rpc("ping").json()["result"] == {}
    assert rpc("no/such/method").json()["error"]["code"] == -32601
    assert client.get("/mcp").status_code == 405
    batch = client.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/initialized"}]).json()
    assert batch == [{"jsonrpc": "2.0", "id": 1, "result": {}}]

    # DNS rebinding and cross-site browser requests are refused.
    assert rpc("ping", headers={"Origin": "https://evil.example"}).status_code == 403
    assert rpc("ping", headers={"Host": "evil.example"}).status_code == 403
    assert rpc("ping", headers={"Origin": "http://localhost:5173"}).status_code == 200

    guide = rpc("resources/read", {"uri": "arcadvtools://guide"}).json()["result"]["contents"][0]["text"]
    assert "條件語法" in guide
    prompt = rpc("prompts/get", {"name": "build_route_from_outline", "arguments": {"outline": "第一章"}}).json()["result"]
    assert "preview_import" in prompt["messages"][0]["content"]["text"] and "第一章" in prompt["messages"][0]["content"]["text"]


def test_access_modes_gate_tools(mode):
    mode("off")
    assert rpc("tools/list").json()["result"]["tools"] == []
    blocked = call("get_project_overview")
    assert blocked["isError"] and "已關閉" in blocked["content"][0]["text"]

    mode("read")
    names = {tool["name"] for tool in rpc("tools/list").json()["result"]["tools"]}
    assert {"get_project_overview", "get_route", "get_node", "search", "validate_flow", "preview_import"} <= names
    assert "commit_import" not in names
    assert call("commit_import", {"preview_id": "x"})["isError"]

    mode("write")
    tools = {tool["name"]: tool for tool in rpc("tools/list").json()["result"]["tools"]}
    assert "commit_import" in tools and tools["commit_import"]["annotations"]["readOnlyHint"] is False
    assert tools["get_route"]["annotations"]["readOnlyHint"] is True


def test_read_tools_return_route_nodes_search_and_issues(mode):
    mode("read")
    overview = call("get_project_overview")["structuredContent"]
    assert overview["project"]["name"] == "幽町奇譚"
    assert {"route_mountain", "investigated_inn"} <= {item["name"] for item in overview["variables"]}
    route = call("get_route", {"include_summaries": True})["structuredContent"]
    assert any(edge["from"] == "CH001" and edge["label"] == "是" for edge in route["edges"])
    node = call("get_node", {"node": "SC002"})["structuredContent"]
    assert node["title"] == "民宿" and node["scripts"] and {item["to"] for item in node["outgoing"]} >= {"CH001"}
    missing = call("get_node", {"node": "ZZ999"})
    assert missing["isError"] and "找不到節點" in missing["content"][0]["text"]
    assert call("get_route", {"chapter": "不存在"})["isError"]
    assert call("search", {"query": "民宿"})["structuredContent"]["results"]
    assert "issues" in call("validate_flow")["structuredContent"]


def test_agent_plan_preview_commit_and_editor_events(mode):
    mode("write")
    latest = client.get(f"/api/projects/{PROJECT}/agent-events").json()["latest"]
    plan = {
        "chapters": [
            {"title": "代理第一章", "nodes": [
                {"key": "a", "title": "開場", "characters": ["主角", "代理新角色"], "time": "清晨"},
                {"key": "q", "title": "要不要幫忙？", "type": "choice"},
                {"key": "yes", "title": "答應幫忙", "effects": [{"variable": "agent_helped", "value": True, "timing": "enter"}, {"variable": "agent_trust", "operation": "add", "value": 2}]},
                {"key": "no", "title": "拒絕"},
                {"key": "gate", "title": "幫過忙嗎？", "type": "condition", "condition": "agent_helped == true"},
                {"key": "dead", "title": "沒有出口的場景"},
            ], "edges": [
                {"from": "a", "to": "q"}, {"from": "q", "to": "yes", "label": "答應"}, {"from": "q", "to": "no", "label": "拒絕"},
                {"from": "yes", "to": "gate"}, {"from": "no", "to": "gate"},
                {"from": "gate", "to": "good", "label": "是"}, {"from": "gate", "to": "bad", "label": "否"},
                {"from": "no", "to": "dead", "condition": "agent_trust > 5"},
            ]},
            {"title": "代理結局", "direction": "DOWN", "nodes": [{"key": "good", "title": "好結局", "type": "ending"}, {"key": "bad", "title": "壞結局", "type": "ending"}]},
        ],
        "variables": [{"name": "agent_helped", "type": "boolean"}, {"name": "agent_trust", "type": "integer", "initial": 0}],
    }
    preview = call("preview_import", {"plan": plan})
    assert not preview["isError"], preview
    data = preview["structuredContent"]
    assert data["will_create"]["cross_chapter_links"] == 2
    assert set(data["will_create"]["new_variables"]) == {"agent_helped", "agent_trust"}
    assert data["characters"]["missing"] == ["代理新角色"]
    assert any(issue["code"] == "死路" and "沒有出口的場景" in issue["message"] for issue in data["flow_issues"])

    broken = call("preview_import", {"plan": {"chapters": [{"title": "x", "nodes": [{"key": "a", "title": "A"}], "edges": [{"from": "a", "to": "zz"}]}]}})
    assert broken["isError"] and "zz" in broken["content"][0]["text"]
    undeclared = call("preview_import", {"plan": {"chapters": [{"title": "x", "nodes": [{"key": "a", "title": "A", "effects": [{"variable": "nope"}]}]}]}})
    assert undeclared["structuredContent"]["undeclared_effect_variables"] == ["nope"]

    committed = call("commit_import", {"preview_id": data["preview_id"]})
    assert not committed["isError"], committed
    result = committed["structuredContent"]
    assert len(result["created_node_ids"]) == 8 and result["created_characters"] == 1 and result["created_variables"] == 2
    assert call("commit_import", {"preview_id": data["preview_id"]})["isError"]  # previews are single use

    graph = client.get(f"/api/projects/{PROJECT}/graph").json()
    by_title = {node["title"]: node for node in graph["nodes"]}
    gate, accept, refuse = by_title["幫過忙嗎？"], by_title["答應幫忙"], by_title["拒絕"]
    assert gate["node_type"] == "condition" and gate["condition_expression"] == "agent_helped == true"
    assert by_title["開場"]["time"] == "清晨" and "由 AI 代理匯入" in by_title["開場"]["developer_notes"]
    variables = {item["name"]: item for item in graph["variables"]}
    effects = [effect for effect in graph["variable_effects"] if effect["node_id"] == accept["id"]]
    assert {(variables_by_id["name"], effect["operation"], effect["value"], effect["timing"]) for effect in effects for variables_by_id in [next(v for v in graph["variables"] if v["id"] == effect["variable_id"])]} == {
        ("agent_helped", "set", "true", "enter"), ("agent_trust", "add", "2", "exit")}
    assert any(edge["source_node_id"] == refuse["id"] and edge["condition_expression"] == "agent_trust > 5" and edge["edge_type"] == "condition" for edge in graph["edges"])
    cross = [edge for edge in graph["edges"] if edge["source_node_id"] == gate["id"]]
    assert {by_id["title"] for edge in cross for by_id in graph["nodes"] if by_id["id"] == edge["target_node_id"]} == {"好結局", "壞結局"}
    # No coordinates were sent, so the server laid the chapters out below the existing map without overlaps.
    imported = [node for node in graph["nodes"] if node["readable_id"] in set(result["created_node_ids"])]
    assert len({(node["position_x"], node["position_y"]) for node in imported}) == len(imported)
    assert min(node["position_y"] for node in imported) > max(node["position_y"] for node in graph["nodes"] if node not in imported)

    events = client.get(f"/api/projects/{PROJECT}/agent-events?since={latest}").json()["events"]
    assert len(events) == 1 and events[0]["backup_id"] == result["backup_id"] and len(events[0]["node_ids"]) == 8
    assert client.get(f"/api/projects/{PROJECT}/agent-events").json()["events"] == []

    for node in imported:
        assert client.delete(f"/api/nodes/{node['id']}").status_code == 200
    for chapter in graph["chapters"]:
        if chapter["title"] in {"代理第一章", "代理結局"}:
            assert client.delete(f"/api/chapters/{chapter['id']}").status_code == 200
    for name in ("agent_helped", "agent_trust"):
        assert client.delete(f"/api/variables/{variables[name]['id']}").status_code == 200
    created_character = next(item for item in graph["characters"] if item["name"] == "代理新角色")
    assert client.delete(f"/api/characters/{created_character['id']}").status_code == 200


def test_text_outline_preview_uses_the_existing_parser(mode):
    mode("read")
    preview = call("preview_import", {"text": "## 第 1 章：測\n### 1-1 開場\n主角出發。\n**戰鬥敵人：** 史萊姆\n（戰鬥）\n"})
    data = preview["structuredContent"]
    assert data["format"] == "outline"
    assert [node["type"] for node in data["nodes"]] == ["scene", "battle"]
    assert call("preview_import", {})["isError"]


def test_safe_mode_blocks_tools(mode, monkeypatch):
    mode("write")
    monkeypatch.setattr(main_module, "PROJECT_SAFE_MODE", {"reason": "test"})
    result = call("get_project_overview")
    assert result["isError"] and "安全檢查" in result["content"][0]["text"]


def test_stdio_bridge_forwards_and_reports_offline_app(monkeypatch):
    bridge = mcp_stdio.Bridge(["http://127.0.0.1:1/mcp"])
    offline = bridge.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert offline[0]["result"]["protocolVersion"] == "2025-06-18" and "無法連線" in offline[0]["result"]["instructions"]
    assert bridge.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) == []
    assert bridge.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "x"}})[0]["result"]["isError"] is True

    def fake_post(message):
        response = client.post("/mcp", json=message)
        return response.status_code, response.json() if response.content else None

    monkeypatch.setattr(bridge, "post", fake_post)
    assert bridge.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"}) == [{"jsonrpc": "2.0", "id": 3, "result": {}}]

    lines = [json.dumps({"jsonrpc": "2.0", "id": 4, "method": "ping"}).encode() + b"\n", b"not json\n"]
    stdout = io.BytesIO()
    monkeypatch.setattr(mcp_stdio, "Bridge", lambda urls: bridge)
    monkeypatch.setattr(mcp_stdio.sys, "stdin", type("In", (), {"buffer": lines})())
    monkeypatch.setattr(mcp_stdio.sys, "stdout", type("Out", (), {"buffer": stdout})())
    assert mcp_stdio.main() == 0
    written = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert written[0] == {"jsonrpc": "2.0", "id": 4, "result": {}} and written[1]["error"]["code"] == -32700
