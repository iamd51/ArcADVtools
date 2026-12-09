from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.story_import import MermaidParseError, parse_mermaid_document, parse_story_document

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


OUTLINE_MARKDOWN = """# 咒術篇大綱

> 施工版說明，不屬於任何章節。

## 第 1 章：怪事
**登場角色：** 主角、測試角色甲、皇甫玲（通訊）
**主要場景：** 事務所、藥鋪
### 1-1 委託上門
**本節登場角色：** 主角、測試角色甲
**時間：** 深夜
**地點：** 事務所
測試角色甲說：「公司出事了。」
兩人決定分頭調查。
### 1-2 藥鋪遇襲
**本節登場角色：** 主角、梁九槐（南洋降頭師，暫名）
怪異包圍藥鋪。
**戰鬥敵人：** 躁動的怪異、受控的怪異
（戰鬥）
---
## 第 2 章：追查
### 2-1 線索
**本節登場角色：** 主角
主角整理線索。
"""


def test_outline_parser_builds_scenes_battles_and_cast():
    from backend.app.story_import import parse_story_document

    plan = parse_story_document(OUTLINE_MARKDOWN)
    assert plan["format"] == "outline" and plan["connect_chapters"] is True
    first, second = plan["diagrams"]
    assert first["title"] == "第 1 章：怪事" and "主要場景：事務所、藥鋪" in first["summary"]
    nodes = {node["key"]: node for node in first["nodes"]}
    assert [node["key"] for node in first["nodes"]] == ["S1", "S2", "S2B"]
    assert nodes["S1"]["title"] == "1-1 委託上門"
    assert nodes["S1"]["character_names"] == ["主角", "測試角色甲"]
    assert nodes["S1"]["time"] == "深夜" and nodes["S1"]["location_name"] == "事務所"
    # Dialogue with a colon stays in the summary instead of becoming a field.
    assert "公司出事了" in nodes["S1"]["summary"] and "兩人決定分頭調查" in nodes["S1"]["summary"]
    assert nodes["S2"]["character_names"] == ["主角", "梁九槐"]
    assert "梁九槐（南洋降頭師，暫名）" in nodes["S2"]["developer_notes"]
    assert nodes["S2B"]["node_type"] == "battle" and nodes["S2B"]["summary"] == "躁動的怪異、受控的怪異"
    assert [(edge["source"], edge["target"]) for edge in first["edges"]] == [("S1", "S2"), ("S2", "S2B")]
    assert second["nodes"][0]["title"] == "2-1 線索"


def test_outline_import_links_characters_connects_chapters_and_creates_missing_cards():
    project_id = "project-yumachi"
    graph = client.get(f"/api/projects/{project_id}/graph").json()
    existing_character = graph["characters"][0]["name"]
    text = OUTLINE_MARKDOWN.replace("主角", existing_character)
    preview = client.post(f"/api/projects/{project_id}/imports/preview", json={"text": text, "format": "auto"})
    assert preview.status_code == 200, preview.text
    plan = preview.json()
    assert plan["format"] == "outline"
    assert existing_character not in plan["missing_characters"]
    assert {"測試角色甲", "梁九槐"} <= set(plan["missing_characters"])

    for diagram in plan["diagrams"]:
        for index, node in enumerate(diagram["nodes"]):
            node["position_x"], node["position_y"] = index * 220, 6000
    response = client.post(f"/api/projects/{project_id}/imports", json={**plan, "create_missing_characters": True})
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result["chapter_ids"]) == 2 and len(result["node_ids"]) == 4
    # 2 edges in chapter 1, 0 in chapter 2, plus one edge joining the chapters.
    assert result["edge_count"] == 3
    after = client.get(f"/api/projects/{project_id}/graph").json()
    created = {item["name"]: item for item in after["characters"] if item["id"] in set(result["character_ids"])}
    assert set(created) == set(plan["missing_characters"])
    nodes = {node["title"]: node for node in after["nodes"] if node["id"] in set(result["node_ids"])}
    first = nodes["1-1 委託上門"]
    assert first["time"] == "深夜" and first["readable_id"].startswith("SC")
    assert set(first["character_ids"]) == {created["測試角色甲"]["id"], next(item["id"] for item in after["characters"] if item["name"] == existing_character)}
    battle = next(node for node in nodes.values() if node["node_type"] == "battle")
    chapter_two_start = nodes["2-1 線索"]
    assert any(edge["source_node_id"] == battle["id"] and edge["target_node_id"] == chapter_two_start["id"] for edge in after["edges"])

    # Without creating cards, unknown names are kept as plain text and nothing new is added.
    second = client.post(f"/api/projects/{project_id}/imports", json={**plan, "create_missing_characters": False, "connect_chapters": False}).json()
    assert second["character_ids"] == [] and second["edge_count"] == 2
    plain = next(node for node in client.get(f"/api/projects/{project_id}/graph").json()["nodes"] if node["id"] == second["node_ids"][0])
    assert "測試角色甲" in plain["characters"]

    for node_id in result["node_ids"] + second["node_ids"]:
        assert client.delete(f"/api/nodes/{node_id}").status_code == 200
    for chapter_id in result["chapter_ids"] + second["chapter_ids"]:
        assert client.delete(f"/api/chapters/{chapter_id}").status_code == 200
    for character_id in result["character_ids"]:
        assert client.delete(f"/api/characters/{character_id}").status_code == 200


def test_outline_accepts_english_and_japanese_field_labels():
    english = "## Chapter 1\n### 1-1 Ambush\n**Time:** Midnight\n**Location:** Apothecary\n**Enemies:** Restless spirits\n"
    japanese = "## 第1章\n### 1-1 襲撃\n**時間：** 深夜\n**場所：** 薬屋\n**敵：** 騒ぐ怪異\n"
    for text, battle_title in ((english, "Battle: Restless spirits"), (japanese, "戦闘：騒ぐ怪異")):
        nodes = parse_story_document(text, "x", "outline")["diagrams"][0]["nodes"]
        scene, battle = nodes
        assert scene["time"] and scene["location_name"]
        assert battle["node_type"] == "battle"
        assert battle["title"] == battle_title


def test_outline_battle_marker_in_english():
    nodes = parse_story_document("## Chapter 1\n### 1-1 Fight\n(Battle)\n", "x", "outline")["diagrams"][0]["nodes"]
    assert [node["node_type"] for node in nodes] == ["scene", "battle"]
    assert nodes[1]["title"] == "Battle: (enemies not specified)"
