from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.story_import import MermaidParseError, parse_mermaid_document

client = TestClient(app)
assert client.post("/api/projects/project-yumachi/open").status_code == 200

NOTION_MARKDOWN = """# 試作流程

前言文字不影響匯入。

## 01｜共通主線
```mermaid
flowchart TD
  S["序章完成<br/>主角入住旅館"] --> A["第一幕<br/>打工生活"]
  A --> GATE{"取得鑰匙？"}
  GATE -->|是| DOOR["打開舊門"]
  GATE -->|否| SEARCH["繼續搜尋小遊戲"]
  SEARCH --> GATE
  DOOR --> REUNION["眾人會合"] --> END["夏日祭典<br/>故事收束"]
  A -.-> SIDE["角色支線<br/>依好感度穿插"]
  SIDE -.-> END
  classDef endnode fill:#e8f7ec
  class END,REUNION endnode
```
讀圖說明文字。

## 02｜支線
```mermaid
graph LR
  %% 註解會被忽略
  P1[支線一] & P2(支線二) --> J((匯合)); J -- 決定 --> B[迎戰守門怪物]
  J ==> NOTE["注意：待補內容"]:::warn
  X -. 待確認 .-> P1
```
"""


def test_parser_reads_notion_markdown_and_infers_types():
    plan = parse_mermaid_document(NOTION_MARKDOWN)
    assert [diagram["title"] for diagram in plan["diagrams"]] == ["01｜共通主線", "02｜支線"]
    first, second = plan["diagrams"]
    assert first["direction"] == "DOWN" and second["direction"] == "RIGHT"
    nodes = {node["key"]: node for node in first["nodes"]}
    assert nodes["S"]["title"] == "序章完成" and nodes["S"]["summary"] == "主角入住旅館"
    assert nodes["GATE"]["node_type"] == "condition"
    assert nodes["SEARCH"]["node_type"] == "minigame"
    assert nodes["END"]["node_type"] == "ending"
    # REUNION carries the ending class but still flows onward, so it stays a scene.
    assert nodes["REUNION"]["node_type"] == "scene"
    edges = {(edge["source"], edge["target"]): edge for edge in first["edges"]}
    assert edges[("GATE", "DOOR")] == {"source": "GATE", "target": "DOOR", "label": "是", "edge_type": "condition"}
    assert edges[("A", "SIDE")]["edge_type"] == "reference"
    assert edges[("REUNION", "END")]["edge_type"] == "normal"

    second_nodes = {node["key"]: node for node in second["nodes"]}
    assert second_nodes["J"]["node_type"] == "junction"
    assert second_nodes["B"]["node_type"] == "battle"
    assert second_nodes["NOTE"]["node_type"] == "note"
    second_edges = {(edge["source"], edge["target"]): edge for edge in second["edges"]}
    assert ("P1", "J") in second_edges and ("P2", "J") in second_edges
    assert second_edges[("J", "B")]["label"] == "決定"
    assert second_edges[("X", "P1")] == {"source": "X", "target": "P1", "label": "待確認", "edge_type": "reference"}


def test_parser_accepts_raw_flowchart_and_rejects_other_text():
    plan = parse_mermaid_document("flowchart LR\n  A --> B\n", "我的圖")
    assert plan["diagrams"][0]["title"] == "我的圖"
    assert len(plan["diagrams"][0]["nodes"]) == 2
    for text in ["只是普通段落", "```mermaid\nsequenceDiagram\n  A->>B: hi\n```"]:
        try:
            parse_mermaid_document(text)
        except MermaidParseError:
            continue
        raise AssertionError("expected a parse error")


def test_mermaid_import_preview_commit_validation_and_bulk_positions():
    project_id = "project-yumachi"
    before = client.get(f"/api/projects/{project_id}/graph").json()
    preview = client.post(f"/api/projects/{project_id}/imports/mermaid/preview", json={"text": NOTION_MARKDOWN})
    assert preview.status_code == 200
    plan = preview.json()
    assert client.post(f"/api/projects/{project_id}/imports/mermaid/preview", json={"text": "nothing here"}).status_code == 422

    plan["diagrams"][1]["include"] = False
    for index, node in enumerate(plan["diagrams"][0]["nodes"]):
        node["position_x"], node["position_y"] = 4000 + index * 10, 3000
    plan["diagrams"][0]["nodes"][0]["node_type"] = "cutscene"
    broken = {"diagrams": [{**plan["diagrams"][0], "edges": [{"source": "S", "target": "missing"}]}]}
    assert client.post(f"/api/projects/{project_id}/imports/mermaid", json=broken).status_code == 400

    response = client.post(f"/api/projects/{project_id}/imports/mermaid", json=plan)
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result["chapter_ids"]) == 1 and len(result["node_ids"]) == len(plan["diagrams"][0]["nodes"])
    assert result["edge_count"] == len(plan["diagrams"][0]["edges"])
    backups = client.get(f"/api/projects/{project_id}/backups").json()
    assert any(item["id"] == result["backup_id"] and item["reason"] == "pre_import" for item in backups)

    graph = client.get(f"/api/projects/{project_id}/graph").json()
    imported = [node for node in graph["nodes"] if node["id"] in set(result["node_ids"])]
    chapter = next(item for item in graph["chapters"] if item["id"] == result["chapter_ids"][0])
    assert chapter["title"] == "01｜共通主線"
    assert chapter["sort_order"] > max(item["sort_order"] for item in before["chapters"])
    first = next(node for node in imported if node["title"] == "序章完成")
    assert first["node_type"] == "cutscene" and first["readable_id"].startswith("CS")
    assert first["position_x"] == 4000 and "Mermaid 匯入" in first["developer_notes"]
    existing_ids = {node["readable_id"] for node in before["nodes"]}
    assert not existing_ids & {node["readable_id"] for node in imported}
    assert client.get(f"/api/nodes/{first['id']}/revisions").json()

    # Reference (dashed) edges are not story flow: SIDE has no flow entry, but END stays reachable only through flow edges.
    issues = client.post(f"/api/projects/{project_id}/validate").json()
    side = next(node for node in imported if node["title"] == "角色支線")
    assert any(issue["code"] == "孤立節點" and issue["entity_id"] == side["id"] for issue in issues)

    moved = [{"id": node["id"], "position_x": 10 + index, "position_y": 20.4} for index, node in enumerate(imported)]
    assert client.put(f"/api/projects/{project_id}/node-positions", json={"positions": moved}).json() == {"updated": len(moved)}
    refreshed = {node["id"]: node for node in client.get(f"/api/projects/{project_id}/graph").json()["nodes"]}
    assert refreshed[imported[0]["id"]]["position_x"] == 10 and refreshed[imported[0]["id"]]["position_y"] == 20
    foreign = client.put(f"/api/projects/{project_id}/node-positions", json={"positions": [{"id": "node-missing", "position_x": 1, "position_y": 1}]})
    assert foreign.status_code == 400

    edge_id = next(edge["id"] for edge in graph["edges"] if edge["source_node_id"] == imported[0]["id"])
    assert client.patch(f"/api/edges/{edge_id}", json={"edge_type": "bogus"}).status_code == 400
    assert client.patch(f"/api/edges/{edge_id}", json={"edge_type": "reference"}).json()["edge_type"] == "reference"

    for node_id in result["node_ids"]:
        assert client.delete(f"/api/nodes/{node_id}").status_code == 200
    assert client.delete(f"/api/chapters/{result['chapter_ids'][0]}").status_code == 200
