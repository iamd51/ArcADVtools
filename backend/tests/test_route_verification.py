import pytest
from fastapi.testclient import TestClient

from backend.app import main as main_module
from backend.app.main import app, node_runtime

client = TestClient(app, base_url="http://127.0.0.1:8000")
assert client.post("/api/projects/project-yumachi/open").status_code == 200
pytestmark = pytest.mark.skipif(node_runtime() is None, reason="No Node.js runtime available")


def call(name, arguments=None):
    return client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments or {}}}).json()["result"]


@pytest.fixture(autouse=True)
def read_mode():
    client.put("/api/mcp/settings", json={"mode": "read"})
    yield
    client.put("/api/mcp/settings", json={"mode": "off"})


def test_tools_are_listed_for_read_only_agents():
    names = {tool["name"] for tool in client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()["result"]["tools"]}
    assert {"simulate_route", "explore_routes"} <= names


def test_simulate_route_follows_choices_flags_and_single_exits():
    result = call("simulate_route", {"choices": ["CH001", "否"]})
    assert not result["isError"], result
    data = result["structuredContent"]
    assert [step["node"]["id"] for step in data["steps"]] == ["SC001", "SC002", "CH001", "SC011", "SC020", "ED01"]
    assert data["at_ending"] and data["stopped_because"] is None
    assert data["flags"] == {"route_mountain": False, "investigated_inn": True}
    assert any(change["flag"] == "investigated_inn" and change["to"] == "true" for step in data["steps"] for change in step["flag_changes"])

    blocked = call("simulate_route", {"choices": ["IF002"]})["structuredContent"]
    assert blocked["current"]["id"] == "SC002" and "investigated_inn" in blocked["stopped_because"]
    forced = call("simulate_route", {"choices": ["IF002"], "ignore_conditions": True, "auto_continue": False})["structuredContent"]
    assert forced["current"]["id"] == "IF002"
    paused = call("simulate_route", {"choices": [], "auto_continue": True})["structuredContent"]
    assert paused["current"]["id"] == "SC002" and len(paused["next_choices"]) == 2
    assert call("simulate_route", {"start": "ZZ999"})["isError"]


def test_explore_routes_finds_reachable_endings_and_unreachable_choices():
    data = call("explore_routes", {"goal": "SC011"})["structuredContent"]
    assert [item["ending"]["id"] for item in data["endings_reached"]] == ["ED01"]
    assert data["endings_unreachable"] == [] and data["dead_ends"] == []
    # In the sample, investigated_inn is only set after leaving SC011, so the SC002 → IF002 route can never open.
    assert any(item["from"] == "SC002" and item["to"] == "IF002" for item in data["choices_never_available"])
    assert any(node["id"] == "IF002" for node in data["nodes_never_visited"])
    assert data["goal"]["reachable"] and [step["node"] for step in data["goal"]["path"]][-1] == "SC011"
    assert "發現" in data["summary"]


def test_missing_node_runtime_is_reported(monkeypatch):
    monkeypatch.setattr(main_module, "node_runtime", lambda: None)
    result = call("explore_routes")
    assert result["isError"] and "Node.js" in result["content"][0]["text"]
