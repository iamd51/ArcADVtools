import pytest
from fastapi.testclient import TestClient

from backend.app.agent_edits import ChangeError, plan_changes
from backend.app.main import app

client = TestClient(app, base_url="http://127.0.0.1:8000")
assert client.post("/api/projects/project-yumachi/open").status_code == 200
PROJECT = "project-yumachi"


def graph():
    return client.get(f"/api/projects/{PROJECT}/graph").json()


def call(name, arguments):
    body = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}).json()
    return body["result"]


@pytest.fixture
def write_mode():
    client.put("/api/mcp/settings", json={"mode": "write"})
    yield
    client.put("/api/mcp/settings", json={"mode": "off"})


def tiny_graph():
    return {
        "chapters": [{"id": "c1", "title": "第一章", "sort_order": 0}],
        "nodes": [
            {"id": "n1", "readable_id": "SC001", "chapter_id": "c1", "node_type": "scene", "title": "開場", "summary": "", "purpose": "", "status": "draft", "time": "", "condition_expression": "", "developer_notes": "", "characters": "", "location": "", "position_x": 0, "position_y": 0},
            {"id": "n2", "readable_id": "ED001", "chapter_id": "c1", "node_type": "ending", "title": "結局", "summary": "", "purpose": "", "status": "draft", "time": "", "condition_expression": "", "developer_notes": "", "characters": "", "location": "", "position_x": 240, "position_y": 0},
        ],
        "edges": [{"id": "e1", "source_node_id": "n1", "target_node_id": "n2", "label": "", "edge_type": "normal", "condition_expression": ""}],
        "variables": [], "variable_effects": [], "characters": [{"name": "主角"}], "locations": [],
    }


def test_plan_resolves_new_keys_places_nodes_and_reports_problems():
    plan = plan_changes(tiny_graph(), [
        {"op": "add_node", "key": "ask", "type": "choice", "title": "要不要？", "after": "SC001", "characters": ["主角", "路人"]},
        {"op": "delete_edge", "from": "SC001", "to": "ED001"},
        {"op": "add_edge", "from": "SC001", "to": "ask"},
        {"op": "add_edge", "from": "ask", "to": "ED001", "label": "好"},
        {"op": "add_node", "key": "other", "title": "另一條路"},
        {"op": "add_edge", "from": "ask", "to": "other", "label": "不好"},
    ])
    new_nodes = [node for node in plan.graph["nodes"] if node["id"].startswith("new:")]
    positions = {(node["position_x"], node["position_y"]) for node in plan.graph["nodes"]}
    assert len(positions) == len(plan.graph["nodes"])  # nothing stacked on top of another card
    ask = next(node for node in new_nodes if node["title"] == "要不要？")
    assert ask["position_x"] > 0 and ask["chapter_id"] == "c1"
    assert any("路人" in warning for warning in plan.warnings)
    assert [op["op"] for op in plan.operations] == ["add_node", "delete_edge", "add_edge", "add_edge", "add_node", "add_edge"]

    for bad, message in [
        ([{"op": "add_edge", "from": "SC001", "to": "missing"}], "找不到節點"),
        ([{"op": "add_node", "key": "SC001", "title": "x"}], "重複"),
        ([{"op": "update_node", "node": "SC001", "type": "weird"}], "不支援"),
        ([{"op": "set_effects", "node": "SC001", "effects": [{"variable": "nope"}]}], "不存在"),
        ([{"op": "add_edge", "from": "SC001", "to": "ED001"}], "已有相同"),
        ([{"op": "teleport"}], "不支援"),
        ([], "至少"),
    ]:
        with pytest.raises(ChangeError, match=message):
            plan_changes(tiny_graph(), bad)


def test_agent_inserts_a_choice_with_flags_then_undo_restores(write_mode):
    before = graph()
    latest = client.get(f"/api/projects/{PROJECT}/agent-events").json()["latest"]
    changes = [
        {"op": "add_variable", "name": "took_photo", "type": "boolean"},
        {"op": "add_node", "key": "ask", "type": "choice", "title": "要不要拍下月台？", "after": "SC001", "characters": ["主角"]},
        {"op": "delete_edge", "from": "SC001", "to": "SC002"},
        {"op": "add_edge", "from": "SC001", "to": "ask"},
        {"op": "add_edge", "from": "ask", "to": "SC002", "label": "不拍"},
        {"op": "add_node", "key": "photo", "title": "拍下月台", "summary": "主角舉起相機。"},
        {"op": "add_edge", "from": "ask", "to": "photo", "label": "拍"},
        {"op": "add_edge", "from": "photo", "to": "SC002"},
        {"op": "set_effects", "node": "photo", "effects": [{"variable": "took_photo", "value": True}]},
        {"op": "update_node", "node": "SC002", "title": "山間民宿", "status": "review"},
        {"op": "update_edge", "from": "CH001", "to": "SC010", "label": "進山吧"},
    ]
    preview = call("preview_changes", {"changes": changes})
    assert not preview["isError"], preview
    data = preview["structuredContent"]
    assert len(data["changes"]) == len(changes) and data["new_issues"] == []
    applied = call("apply_changes", {"preview_id": data["preview_id"]})
    assert not applied["isError"], applied
    result = applied["structuredContent"]
    assert len(result["created"]) == 2 and result["updated"] == ["SC002"]
    assert result["created"][0].startswith("CH")

    after = graph()
    nodes = {node["readable_id"]: node for node in after["nodes"]}
    ask = next(node for node in after["nodes"] if node["title"] == "要不要拍下月台？")
    photo = next(node for node in after["nodes"] if node["title"] == "拍下月台")
    assert nodes["SC002"]["title"] == "山間民宿" and nodes["SC002"]["status"] == "review"
    assert ask["node_type"] == "choice" and ask["character_ids"]
    edges = {(edge["source_node_id"], edge["target_node_id"]): edge for edge in after["edges"]}
    assert (nodes["SC001"]["id"], nodes["SC002"]["id"]) not in edges
    assert edges[(ask["id"], photo["id"])]["label"] == "拍" and edges[(nodes["CH001"]["id"], nodes["SC010"]["id"])]["label"] == "進山吧"
    took = next(item for item in after["variables"] if item["name"] == "took_photo")
    assert any(effect["node_id"] == photo["id"] and effect["variable_id"] == took["id"] and effect["value"] == "true" for effect in after["variable_effects"])
    revisions = client.get(f"/api/nodes/{nodes['SC002']['id']}/revisions").json()
    assert revisions[0]["summary"] == "由 AI 代理修改"

    events = client.get(f"/api/projects/{PROJECT}/agent-events?since={latest}").json()["events"]
    assert events[-1]["kind"] == "edit" and set(events[-1]["node_ids"]) == {ask["id"], photo["id"], nodes["SC002"]["id"]}
    backups = client.get(f"/api/projects/{PROJECT}/backups").json()
    assert any(item["id"] == result["backup_id"] and item["reason"] == "pre_agent" for item in backups)
    assert call("apply_changes", {"preview_id": data["preview_id"]})["isError"]

    # One-click undo restores the pre-agent backup.
    assert client.post(f"/api/projects/{PROJECT}/backups/{result['backup_id']}/restore").status_code == 200
    restored = graph()
    assert {node["id"] for node in restored["nodes"]} == {node["id"] for node in before["nodes"]}
    assert next(node for node in restored["nodes"] if node["readable_id"] == "SC002")["title"] == before_title(before, "SC002")


def before_title(snapshot, readable_id):
    return next(node["title"] for node in snapshot["nodes"] if node["readable_id"] == readable_id)


def test_stale_previews_and_protected_deletes_are_refused(write_mode):
    preview = call("preview_changes", {"changes": [{"op": "update_node", "node": "SC001", "summary": "代理版本"}]})["structuredContent"]
    sc001 = next(node for node in graph()["nodes"] if node["readable_id"] == "SC001")
    assert client.patch(f"/api/nodes/{sc001['id']}", json={"summary": "使用者剛剛改的"}).status_code == 200
    stale = call("apply_changes", {"preview_id": preview["preview_id"]})
    assert stale["isError"] and "重新呼叫 preview_changes" in stale["content"][0]["text"]
    assert next(node for node in graph()["nodes"] if node["readable_id"] == "SC001")["summary"] == "使用者剛剛改的"
    client.patch(f"/api/nodes/{sc001['id']}", json={"summary": sc001["summary"]})

    attachments = {node["readable_id"] for node in graph()["nodes"] if client.get(f"/api/nodes/{node['id']}/attachments").json()}
    if attachments:
        refused = call("preview_changes", {"changes": [{"op": "delete_node", "node": sorted(attachments)[0]}]})
        assert refused["isError"] and "附件" in refused["content"][0]["text"]
    deletable = next(node for node in graph()["nodes"] if node["readable_id"] not in attachments and node["node_type"] != "ending")
    warned = call("preview_changes", {"changes": [{"op": "delete_node", "node": deletable["readable_id"]}]})
    assert not warned["isError"]
    assert call("preview_changes", {"changes": [{"op": "set_effects", "node": "SC001", "effects": [{"variable": "missing_flag"}]}]})["isError"]

    client.put("/api/mcp/settings", json={"mode": "read"})
    assert not call("preview_changes", {"changes": [{"op": "update_node", "node": "SC001", "title": "x"}]})["isError"]
    assert call("apply_changes", {"preview_id": "anything"})["isError"]
