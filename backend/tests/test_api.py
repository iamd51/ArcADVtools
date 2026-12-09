from fastapi.testclient import TestClient
from pathlib import Path
import json
import shutil
import sqlite3
import zipfile
import io
import pytest
from PIL import Image
from alembic import command
from openpyxl import load_workbook
from sqlalchemy import event

from backend.app import main as main_module
from backend.app.main import PROJECTS_ROOT, RESTORED_PROJECTS, app
from backend.app.migrations import SCHEMA_REVISION, migrate_database, migration_config
from backend.app.projects import CUSTOM_TEMPLATE_FORMAT_VERSION, CUSTOM_TEMPLATES_ROOT


client = TestClient(app)
assert client.post("/api/projects/project-yumachi/open").status_code == 200


def test_health_and_seed_graph():
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["version"] == "0.1.8"
    assert health["schema_revision"] == SCHEMA_REVISION
    response = client.get("/api/projects/project-yumachi/graph")
    assert response.status_code == 200
    graph = response.json()
    assert graph["project"]["name"] == "幽町奇譚"
    assert len(graph["nodes"]) >= 8
    assert len(graph["edges"]) >= 9
    assert len(graph["variable_effects"]) >= 3


def test_migration_upgrades_existing_schema_with_latest_tables(tmp_path):
    database = tmp_path / "version-one.db"
    config = migration_config(database)
    command.upgrade(config, "0001_initial")
    assert migrate_database(database) == SCHEMA_REVISION
    connection = sqlite3.connect(database)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"variable_effects", "node_revisions", "node_characters"}.issubset(tables)
        asset_columns = {row[1] for row in connection.execute("PRAGMA table_info(assets)")}
        assert "annotation_json" in asset_columns
        node_columns = {row[1] for row in connection.execute("PRAGMA table_info(story_nodes)")}
        assert "location_id" in node_columns
    finally:
        connection.close()


def test_resource_link_migration_preserves_existing_node_children(tmp_path):
    database = tmp_path / "resource-link-preservation.db"
    config = migration_config(database)
    command.upgrade(config, "0004_asset_annotations")
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?)", ("p1", "舊專案", "", "zh-TW", "{}", "now", "now"))
        connection.execute("INSERT INTO chapters VALUES (?, ?, ?, ?, ?, ?)", ("c1", "p1", "第一章", "", 0, "draft"))
        node_values = ("n1", "c1", "SC001", "scene", "舊節點", "摘要", "", "draft", 0, 0, "舊地點", "夜", "舊角色", "", "", "")
        connection.execute("INSERT INTO story_nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", node_values)
        connection.execute("INSERT INTO story_nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", ("n2", "c1", "SC002", "scene", "下一節", "", "", "draft", 100, 0, "未登錄地點", "", "未登錄角色", "", "", ""))
        connection.execute("INSERT INTO story_edges VALUES (?, ?, ?, ?, ?, ?)", ("e1", "n1", "n2", "", "normal", ""))
        connection.execute("INSERT INTO node_documents VALUES (?, ?, ?, ?)", ("n1", '{"type":"doc","content":[]}', "舊正文", "now"))
        connection.execute("INSERT INTO characters VALUES (?, ?, ?, ?, ?, ?, ?)", ("char1", "p1", "舊角色", "主角", "", "", "draft"))
        connection.execute("INSERT INTO locations VALUES (?, ?, ?, ?, ?, ?, ?)", ("loc1", "p1", "舊地點", "舊區域", "", "", "draft"))
        connection.commit()
    finally:
        connection.close()

    assert migrate_database(database) == SCHEMA_REVISION
    connection = sqlite3.connect(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM story_edges").fetchone()[0] == 1
        assert connection.execute("SELECT plain_text FROM node_documents WHERE node_id = 'n1'").fetchone()[0] == "舊正文"
        assert connection.execute("SELECT location_id FROM story_nodes WHERE id = 'n1'").fetchone()[0] == "loc1"
        assert connection.execute("SELECT character_id FROM node_characters WHERE node_id = 'n1'").fetchone()[0] == "char1"
        unmatched = connection.execute("SELECT location, characters, location_id FROM story_nodes WHERE id = 'n2'").fetchone()
        assert unmatched == ("未登錄地點", "未登錄角色", None)
        assert connection.execute("SELECT COUNT(*) FROM node_characters WHERE node_id = 'n2'").fetchone()[0] == 0
    finally:
        connection.close()


def test_migration_refuses_incomplete_legacy_database(tmp_path):
    database = tmp_path / "incomplete.db"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE projects (id TEXT PRIMARY KEY)")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(RuntimeError, match="missing tables"):
        migrate_database(database)


def test_migration_recovers_unstamped_version_two_database(tmp_path):
    database = tmp_path / "unstamped-version-two.db"
    config = migration_config(database)
    command.upgrade(config, "0002_variable_effects")
    connection = sqlite3.connect(database)
    try:
        connection.execute("DROP TABLE alembic_version")
        connection.commit()
    finally:
        connection.close()
    assert migrate_database(database) == SCHEMA_REVISION
    connection = sqlite3.connect(database)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "node_revisions" in tables
    finally:
        connection.close()


def test_migration_recovers_unstamped_version_three_database(tmp_path):
    database = tmp_path / "unstamped-version-three.db"
    config = migration_config(database)
    command.upgrade(config, "0003_node_revisions")
    connection = sqlite3.connect(database)
    try:
        connection.execute("DROP TABLE alembic_version")
        connection.commit()
    finally:
        connection.close()


def test_migration_recovers_unstamped_version_four_database(tmp_path):
    database = tmp_path / "unstamped-version-four.db"
    config = migration_config(database)
    command.upgrade(config, "0004_asset_annotations")
    connection = sqlite3.connect(database)
    try:
        connection.execute("DROP TABLE alembic_version")
        connection.commit()
    finally:
        connection.close()
    assert migrate_database(database) == SCHEMA_REVISION
    connection = sqlite3.connect(database)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        node_columns = {row[1] for row in connection.execute("PRAGMA table_info(story_nodes)")}
        assert "node_characters" in tables
        assert "location_id" in node_columns
    finally:
        connection.close()
    assert migrate_database(database) == SCHEMA_REVISION
    connection = sqlite3.connect(database)
    try:
        asset_columns = {row[1] for row in connection.execute("PRAGMA table_info(assets)")}
        assert "annotation_json" in asset_columns
    finally:
        connection.close()


def test_validation_reports_seed_warning():
    response = client.post("/api/projects/project-yumachi/validate")
    assert response.status_code == 200
    issues = response.json()
    assert any(issue["code"] == "未定義變數" for issue in issues)


def test_node_revision_checkpoint_compare_and_restore():
    node_id = "node-revision-test"
    graph = client.get("/api/projects/project-yumachi/graph").json()
    variable_id = graph["variables"][0]["id"]
    created = client.post("/api/projects/project-yumachi/nodes", json={
        "id": node_id, "chapter_id": graph["chapters"][0]["id"], "readable_id": "REV001",
        "node_type": "scene", "title": "版本測試", "position_x": 0, "position_y": 0,
    })
    assert created.status_code == 200
    try:
        document = {"node_id": node_id, "tiptap_json": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "第一版正文"}]}]}, "plain_text": "第一版正文"}
        assert client.put(f"/api/nodes/{node_id}/document", json=document).status_code == 200
        scripts = [{
            "id": "script-revision-test", "node_id": node_id, "sort_order": 1, "block_type": "TALK",
            "speaker": "主角", "text": "第一版台詞", "expression": "", "command": "", "background": "", "sound": "", "notes": "",
        }]
        assert client.put(f"/api/nodes/{node_id}/script-blocks", json=scripts).status_code == 200
        effects = [{"id": "effect-revision-test", "node_id": node_id, "variable_id": variable_id, "sort_order": 1, "operation": "set", "value": "true", "timing": "exit"}]
        assert client.put(f"/api/nodes/{node_id}/variable-effects", json=effects).status_code == 200

        checkpoint = client.post(f"/api/nodes/{node_id}/revisions", json={"summary": "第一版完成"})
        assert checkpoint.status_code == 200
        checkpoint_data = checkpoint.json()
        assert checkpoint_data["reason"] == "manual"
        assert checkpoint_data["word_count"] == 5
        assert checkpoint_data["script_count"] == 1
        assert checkpoint_data["effect_count"] == 1

        project_revisions = client.get(
            "/api/projects/project-yumachi/revisions",
            params={"q": "REV001", "reason": "manual", "chapter_id": graph["chapters"][0]["id"]},
        )
        assert project_revisions.status_code == 200
        revision_page = project_revisions.json()
        assert revision_page["total"] == 1
        assert revision_page["items"][0]["id"] == checkpoint_data["id"]
        assert revision_page["items"][0]["node_readable_id"] == "REV001"
        assert revision_page["items"][0]["node_title"] == "版本測試"
        assert revision_page["items"][0]["chapter_title"] == graph["chapters"][0]["title"]
        assert client.get("/api/projects/project-yumachi/revisions", params={"q": "找不到的版本"}).json()["total"] == 0
        assert client.get("/api/projects/project-yumachi/revisions", params={"reason": "unknown"}).status_code == 400
        assert client.get("/api/projects/missing/revisions").status_code == 404

        assert client.patch(f"/api/nodes/{node_id}", json={"title": "第二版標題"}).status_code == 200
        assert client.put(f"/api/nodes/{node_id}/document", json={**document, "tiptap_json": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "第二版正文"}]}]}, "plain_text": "第二版正文"}).status_code == 200
        detail = client.get(f"/api/nodes/{node_id}/revisions/{checkpoint_data['id']}")
        assert detail.status_code == 200
        assert detail.json()["snapshot"]["node"]["title"] == "版本測試"
        assert detail.json()["current_snapshot"]["node"]["title"] == "第二版標題"

        restored = client.post(f"/api/nodes/{node_id}/revisions/{checkpoint_data['id']}/restore")
        assert restored.status_code == 200
        assert restored.json()["reason"] == "restore"
        assert client.get(f"/api/nodes/{node_id}/document").json()["plain_text"] == "第一版正文"
        assert client.get(f"/api/nodes/{node_id}/script-blocks").json()[0]["text"] == "第一版台詞"
        assert client.get(f"/api/nodes/{node_id}/variable-effects").json()[0]["value"] == "true"
        node = next(item for item in client.get("/api/projects/project-yumachi/graph").json()["nodes"] if item["id"] == node_id)
        assert node["title"] == "版本測試"
        reasons = [item["reason"] for item in client.get(f"/api/nodes/{node_id}/revisions").json()[:2]]
        assert reasons == ["restore", "pre_restore"]
    finally:
        client.delete(f"/api/nodes/{node_id}")


def test_all_supported_node_types_round_trip_and_unknown_type_is_rejected():
    supported = ["scene", "choice", "condition", "battle", "minigame", "cutscene", "junction", "ending", "note"]
    created_ids = []
    try:
        for index, node_type in enumerate(supported, 1):
            node_id = f"node-type-api-{node_type}"
            client.delete(f"/api/nodes/{node_id}")
            response = client.post("/api/projects/project-yumachi/nodes", json={
                "id": node_id,
                "chapter_id": "chapter-1",
                "readable_id": f"QA{index:03d}",
                "node_type": node_type,
                "title": f"{node_type} 測試節點",
                "summary": "節點類型 API 驗收",
                "position_x": 100 + index * 20,
                "position_y": 120,
            })
            assert response.status_code == 200
            assert response.json()["node_type"] == node_type
            created_ids.append(node_id)

        assert client.patch(f"/api/nodes/{created_ids[0]}", json={"node_type": "unknown"}).status_code == 400
        assert client.post("/api/projects/project-yumachi/nodes", json={
            "id": "node-type-api-invalid", "chapter_id": "chapter-1", "readable_id": "QA999",
            "node_type": "unknown", "title": "錯誤類型", "position_x": 0, "position_y": 0,
        }).status_code == 400
    finally:
        for node_id in created_ids:
            client.delete(f"/api/nodes/{node_id}")


def test_design_note_is_exempt_from_flow_warnings():
    data = {
        "nodes": [
            {"id": "start", "readable_id": "SC001", "node_type": "scene", "title": "開始", "condition_expression": ""},
            {"id": "end", "readable_id": "ED001", "node_type": "ending", "title": "結束", "condition_expression": ""},
            {"id": "note", "readable_id": "NT001", "node_type": "note", "title": "待辦", "condition_expression": ""},
        ],
        "edges": [{"id": "edge", "source_node_id": "start", "target_node_id": "end", "condition_expression": ""}],
        "variables": [],
        "variable_effects": [],
    }
    issues = main_module.project_issues(data)
    assert not any(issue.get("entity_id") == "note" and issue["code"] in {"孤立節點", "死路"} for issue in issues)


def test_global_project_search_groups():
    body_results = client.get("/api/projects/project-yumachi/search", params={"q": "我的行李怎麼會在這裡"}).json()["results"]
    assert any(item["kind"] == "document" and item["node_id"] == "node-sc002" for item in body_results)
    character_results = client.get("/api/projects/project-yumachi/search", params={"q": "房東"}).json()["results"]
    assert any(item["kind"] == "character" and item["title"] == "房東" for item in character_results)
    asset_results = client.get("/api/projects/project-yumachi/search", params={"q": "station.png"}).json()["results"]
    assert any(item["kind"] == "asset" and item.get("thumbnail_url") for item in asset_results)
    assert client.get("/api/projects/project-yumachi/search", params={"q": ""}).json()["results"] == []


def test_edge_update_and_delete_round_trip():
    edge_id = "edge-api-roundtrip"
    client.delete(f"/api/edges/{edge_id}")
    created = client.post("/api/projects/project-yumachi/edges", json={
        "id": edge_id, "source_node_id": "node-sc001", "target_node_id": "node-ed01",
        "label": "測試路線", "edge_type": "normal", "condition_expression": "",
    })
    assert created.status_code == 200
    updated = client.patch(f"/api/edges/{edge_id}", json={"label": "條件路線", "edge_type": "condition", "condition_expression": "has_key == true"})
    assert updated.status_code == 200
    assert (updated.json()["label"], updated.json()["edge_type"], updated.json()["condition_expression"]) == ("條件路線", "condition", "has_key == true")
    assert client.delete(f"/api/edges/{edge_id}").status_code == 200
    assert all(item["id"] != edge_id for item in client.get("/api/projects/project-yumachi/graph").json()["edges"])


def test_node_duplicate_copies_content_scripts_and_asset_usages():
    duplicate_id = "node-api-duplicate"
    client.delete(f"/api/nodes/{duplicate_id}")
    source_document = client.get("/api/nodes/node-sc002/document").json()
    source_scripts = client.get("/api/nodes/node-sc002/script-blocks").json()
    response = client.post("/api/nodes/node-sc002/duplicate", json={
        "id": duplicate_id,
        "readable_id": "SC998",
        "title": "民宿副本",
        "position_x": 620,
        "position_y": 330,
    })
    assert response.status_code == 200
    duplicated = response.json()
    assert (duplicated["id"], duplicated["readable_id"], duplicated["title"]) == (duplicate_id, "SC998", "民宿副本")
    assert client.get(f"/api/nodes/{duplicate_id}/document").json()["plain_text"] == source_document["plain_text"]
    copied_scripts = client.get(f"/api/nodes/{duplicate_id}/script-blocks").json()
    assert len(copied_scripts) == len(source_scripts)
    assert [item["text"] for item in copied_scripts] == [item["text"] for item in source_scripts]
    inn = next(asset for asset in client.get("/api/projects/project-yumachi/assets").json() if asset["id"] == "asset-seed-inn")
    assert any(item["entity_id"] == duplicate_id for item in inn["usages"])
    assert client.delete(f"/api/nodes/{duplicate_id}").status_code == 200


def test_asset_listing_uses_a_bounded_number_of_queries():
    select_statements: list[str] = []

    def record_select(_, __, statement, ___, ____, _____):
        if statement.lstrip().upper().startswith("SELECT"):
            select_statements.append(statement)

    event.listen(main_module.engine, "before_cursor_execute", record_select)
    try:
        response = client.get("/api/projects/project-yumachi/assets")
    finally:
        event.remove(main_module.engine, "before_cursor_execute", record_select)

    assert response.status_code == 200
    assert len(response.json()) >= 3
    assert len(select_statements) <= 3


def test_document_round_trip():
    payload = {
        "node_id": "node-sc001",
        "tiptap_json": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "測試正文"}]}]},
        "plain_text": "測試正文",
    }
    assert client.put("/api/nodes/node-sc001/document", json=payload).status_code == 200
    assert client.get("/api/nodes/node-sc001/document").json()["plain_text"] == "測試正文"


def test_export_html_xlsx_and_pdf():
    html = client.get("/api/projects/project-yumachi/exports/html")
    assert html.status_code == 200
    assert "window.__PROJECT_DATA__" in html.text
    assert "幽町奇譚" in html.text
    assert "劇情路線總覽" in html.text
    assert 'id="mapViewport"' in html.text
    assert "function renderRouteMap()" in html.text
    assert "marker-end" in html.text
    assert "zoomMap" in html.text
    xlsx = client.get("/api/projects/project-yumachi/exports/xlsx")
    assert xlsx.status_code == 200
    assert xlsx.content.startswith(b"PK")
    workbook = load_workbook(io.BytesIO(xlsx.content), read_only=True)
    variable_sheet = workbook["04_變數與旗標"]
    assert [cell.value for cell in next(variable_sheet.iter_rows())] == ["名稱", "型別", "初始值", "設定位置", "使用位置", "說明"]
    assert any("SC010" in str(row[3].value) for row in variable_sheet.iter_rows(min_row=2))
    assert workbook["07_ArcADVtools資料"].sheet_state == "hidden"
    assert [cell.value for cell in next(workbook["07_ArcADVtools資料"].iter_rows())] == ["實體", "可讀編號／名稱", "UUID"]
    workbook.close()
    pdf = client.get("/api/projects/project-yumachi/exports/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 20_000


def test_image_annotations_are_non_destructive_and_exported():
    asset_id = "asset-seed-inn"
    initial = client.get(f"/api/assets/{asset_id}/annotations")
    assert initial.status_code == 200
    original_document = initial.json()["annotations"]
    image_url = initial.json()["url"]
    original_image = client.get(image_url).content
    annotations = [
        {"id": "annotation-arrow", "type": "arrow", "color": "#ef4444", "x": .12, "y": .18, "x2": .44, "y2": .36},
        {"id": "annotation-rectangle", "type": "rectangle", "color": "#f59e0b", "x": .54, "y": .14, "width": .28, "height": .25},
        {"id": "annotation-number", "type": "number", "color": "#176fe5", "x": .32, "y": .68, "number": 3},
        {"id": "annotation-text", "type": "text", "color": "#22c55e", "x": .52, "y": .72, "text": "美術重點"},
        {"id": "annotation-blur", "type": "blur", "color": "#ffffff", "x": .05, "y": .76, "width": .18, "height": .14},
    ]
    try:
        saved = client.put(f"/api/assets/{asset_id}/annotations", json={"annotations": annotations})
        assert saved.status_code == 200
        assert saved.json()["annotations"] == annotations
        assert client.get(image_url).content == original_image

        assets = client.get("/api/projects/project-yumachi/assets").json()
        assert next(item for item in assets if item["id"] == asset_id)["annotation_count"] == 5
        by_node = client.get("/api/nodes/node-sc002/cover-annotations")
        assert by_node.status_code == 200
        assert by_node.json()["annotations"] == annotations

        exported = client.get("/api/projects/project-yumachi/exports/html")
        assert exported.status_code == 200
        assert "renderAnnotatedCover" in exported.text
        assert "美術重點" in exported.text
        printable = main_module.printable_annotated_cover({
            "cover_url": image_url, "cover_width": 1000, "cover_height": 2000,
            "title": "民宿", "cover_annotations": annotations,
        })
        assert "annotated-cover" in printable and "annotation-image-plane" in printable
        assert "width:28.1250%" in printable and "美術重點" in printable and "printArrow0" in printable

        published = client.post("/api/projects/project-yumachi/publishes/figma")
        assert published.status_code == 200
        figma_payload = client.get("/api/figma/publish/latest").json()
        figma_node = next(item for item in figma_payload["nodes"] if item["id"] == "node-sc002")
        assert figma_node["cover_annotations"] == annotations

        invalid = client.put(f"/api/assets/{asset_id}/annotations", json={"annotations": [{
            "id": "bad", "type": "circle", "color": "#ef4444", "x": .2, "y": .2,
        }]})
        assert invalid.status_code == 400
    finally:
        client.put(f"/api/assets/{asset_id}/annotations", json={"annotations": original_document})


def test_figma_publish_snapshot_round_trip(tmp_path, monkeypatch):
    latest_file = tmp_path / "latest.json"
    monkeypatch.setattr(main_module, "FIGMA_LATEST_FILE", latest_file)
    published = client.post("/api/projects/project-yumachi/publishes/figma")
    assert published.status_code == 200
    summary = published.json()
    assert summary["project_name"] == "幽町奇譚"
    assert summary["node_count"] >= 8
    assert summary["edge_count"] >= 9
    assert len(summary["revision"]) == 64
    assert latest_file.is_file()

    latest = client.get("/api/figma/publish/latest")
    assert latest.status_code == 200
    payload = latest.json()
    assert payload["format"] == "arcadv-figma-publish"
    assert payload["version"] == 1
    assert payload["revision"] == summary["revision"]
    assert all("chapter_title" in node and "document_excerpt" in node for node in payload["nodes"])
    assert any(node["cover_data_url"].startswith("data:image/") for node in payload["nodes"])


def test_rich_text_table_link_underline_and_script_fields():
    document = {
        "node_id": "node-sc001",
        "tiptap_json": {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "線索", "marks": [
                {"type": "underline"}, {"type": "link", "attrs": {"href": "https://example.com"}},
            ]}]},
            {"type": "table", "content": [{"type": "tableRow", "content": [
                {"type": "tableHeader", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "欄位"}]}]},
                {"type": "tableCell", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "內容"}]}]},
            ]}]},
        ]},
        "plain_text": "線索\n欄位\n內容",
    }
    assert client.put("/api/nodes/node-sc001/document", json=document).status_code == 200
    script = [{
        "id": "script-rich-fields", "node_id": "node-sc001", "sort_order": 1,
        "block_type": "TALK", "speaker": "主角", "text": "這裡有線索。",
        "expression": "困惑", "command": "camera shake 0.3", "background": "民宿",
        "sound": "提示音", "notes": "演出確認後交付",
    }]
    assert client.put("/api/nodes/node-sc001/script-blocks", json=script).status_code == 200
    saved = client.get("/api/nodes/node-sc001/script-blocks").json()[0]
    assert (saved["expression"], saved["command"], saved["notes"]) == ("困惑", "camera shake 0.3", "演出確認後交付")
    exported = client.get("/api/projects/project-yumachi/exports/html")
    assert "https://example.com" in exported.text and "<u>線索" in exported.text
    assert "<table>" in exported.text and "<th>" in exported.text and "<td>" in exported.text
    assert client.put("/api/nodes/node-sc001/script-blocks", json=[]).status_code == 200
    assert client.put("/api/nodes/node-sc001/document", json={"node_id": "node-sc001", "tiptap_json": {"type": "doc", "content": []}, "plain_text": ""}).status_code == 200


def test_attachment_round_trip_and_offline_export():
    upload = client.post(
        "/api/nodes/node-sc002/attachments",
        files={"file": ("企劃備註.txt", "附件測試內容".encode("utf-8"), "text/plain")},
    )
    assert upload.status_code == 200
    item = upload.json()
    listing = client.get("/api/nodes/node-sc002/attachments").json()
    assert any(row["id"] == item["id"] for row in listing)
    downloaded = client.get(item["download_url"])
    assert downloaded.content.decode("utf-8") == "附件測試內容"
    exported = client.get("/api/projects/project-yumachi/exports/html")
    assert "企劃備註.txt" in exported.text
    assert client.delete(f"/api/attachments/{item['id']}").status_code == 200


def test_assets_include_usage_backlinks():
    response = client.get("/api/projects/project-yumachi/assets")
    assert response.status_code == 200
    assets = response.json()
    assert len(assets) >= 3
    inn = next(asset for asset in assets if asset["id"] == "asset-seed-inn")
    assert {usage["entity_id"] for usage in inn["usages"]} >= {"node-sc002", "node-sc011"}


def test_asset_picker_inline_image_and_offline_export():
    assets = client.get("/api/projects/project-yumachi/assets").json()
    inn = next(asset for asset in assets if asset["id"] == "asset-seed-inn")
    assert client.get(inn["thumbnail_url"]).status_code == 200
    used = client.post("/api/assets/asset-seed-inn/use", json={"entity_id": "node-sc001", "usage_role": "body_inline"})
    assert used.status_code == 200
    document = {
        "node_id": "node-sc001",
        "tiptap_json": {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "圖片之前"}]},
            {"type": "image", "attrs": {"src": used.json()["url"], "alt": "行內測試圖"}},
        ]},
        "plain_text": "圖片之前",
    }
    assert client.put("/api/nodes/node-sc001/document", json=document).status_code == 200
    usages = next(asset for asset in client.get("/api/projects/project-yumachi/assets").json() if asset["id"] == "asset-seed-inn")["usages"]
    assert any(item["entity_id"] == "node-sc001" and item["usage_role"] == "body_inline" for item in usages)
    exported = client.get("/api/projects/project-yumachi/exports/html")
    assert "行內測試圖" in exported.text
    assert "data:image" in exported.text
    assert client.put("/api/nodes/node-sc001/document", json={"node_id": "node-sc001", "tiptap_json": {"type": "doc", "content": []}, "plain_text": ""}).status_code == 200
    assert client.delete("/api/assets/asset-seed-inn").status_code == 409

    image_bytes = io.BytesIO()
    Image.new("RGB", (8, 8), (40, 90, 150)).save(image_bytes, format="PNG")
    imported = client.post("/api/projects/project-yumachi/assets/import", files={"file": ("待刪素材.png", image_bytes.getvalue(), "image/png")})
    assert imported.status_code == 200
    asset_id = imported.json()["id"]
    assert client.delete(f"/api/assets/{asset_id}").status_code == 200


def test_story_reference_crud_and_chapter_protection():
    graph = client.get("/api/projects/project-yumachi/graph").json()
    assert {item["name"] for item in graph["characters"]} >= {"主角", "房東"}
    assert {item["name"] for item in graph["locations"]} >= {"幽町車站", "祠堂遺跡"}

    character = client.post("/api/projects/project-yumachi/characters", json={"name": "測試角色", "role": "配角"})
    assert character.status_code == 200
    character_id = character.json()["id"]
    assert client.patch(f"/api/characters/{character_id}", json={"description": "角色說明"}).json()["description"] == "角色說明"
    assert client.delete(f"/api/characters/{character_id}").status_code == 200

    variable = client.post("/api/projects/project-yumachi/variables", json={"name": "test_flag", "data_type": "boolean", "initial_value": "false"})
    assert variable.status_code == 200
    variable_id = variable.json()["id"]
    assert client.patch(f"/api/variables/{variable_id}", json={"initial_value": "true"}).json()["initial_value"] == "true"
    assert client.delete(f"/api/variables/{variable_id}").status_code == 200

    chapter = client.post("/api/projects/project-yumachi/chapters", json={"title": "測試章節"})
    assert chapter.status_code == 200
    chapter_id = chapter.json()["id"]
    assert client.patch(f"/api/chapters/{chapter_id}", json={"title": "測試章節（改）"}).json()["title"] == "測試章節（改）"
    assert client.delete(f"/api/chapters/{chapter_id}").status_code == 200
    assert client.delete("/api/chapters/chapter-1").status_code == 409


def test_node_resource_links_rename_usage_duplicate_and_delete_protection():
    graph = client.get("/api/projects/project-yumachi/graph").json()
    original = next(item for item in graph["nodes"] if item["id"] == "node-sc001")
    character_id = "character-link-test"
    location_id = "location-link-test"
    client.delete(f"/api/characters/{character_id}")
    client.delete(f"/api/locations/{location_id}")
    assert client.post("/api/projects/project-yumachi/characters", json={"id": character_id, "name": "測試嚮導", "role": "關鍵配角"}).status_code == 200
    assert client.post("/api/projects/project-yumachi/locations", json={"id": location_id, "name": "測試密室", "region": "地下區域"}).status_code == 200

    linked = client.patch("/api/nodes/node-sc001", json={"character_ids": [character_id, "character-protagonist"], "location_id": location_id})
    assert linked.status_code == 200, linked.text
    assert linked.json()["character_ids"] == [character_id, "character-protagonist"]
    assert linked.json()["characters"] == "測試嚮導、主角"
    assert (linked.json()["location_id"], linked.json()["location"]) == (location_id, "測試密室")

    renamed_character = client.patch(f"/api/characters/{character_id}", json={"name": "改名嚮導"})
    renamed_location = client.patch(f"/api/locations/{location_id}", json={"name": "改名密室"})
    assert renamed_character.json()["usage_node_ids"] == ["node-sc001"]
    assert renamed_location.json()["usage_node_ids"] == ["node-sc001"]
    refreshed = next(item for item in client.get("/api/projects/project-yumachi/graph").json()["nodes"] if item["id"] == "node-sc001")
    assert refreshed["characters"] == "改名嚮導、主角"
    assert refreshed["location"] == "改名密室"
    assert client.delete(f"/api/characters/{character_id}").status_code == 409
    assert client.delete(f"/api/locations/{location_id}").status_code == 409

    duplicate_id = "node-resource-link-duplicate"
    client.delete(f"/api/nodes/{duplicate_id}")
    duplicated = client.post("/api/nodes/node-sc001/duplicate", json={"id": duplicate_id, "readable_id": "SC996", "title": "關聯副本"})
    assert duplicated.status_code == 200, duplicated.text
    assert duplicated.json()["character_ids"] == [character_id, "character-protagonist"]
    assert duplicated.json()["location_id"] == location_id
    assert client.delete(f"/api/nodes/{duplicate_id}").status_code == 200

    assert client.patch("/api/nodes/node-sc001", json=original).status_code == 200
    assert client.delete(f"/api/characters/{character_id}").status_code == 200
    assert client.delete(f"/api/locations/{location_id}").status_code == 200


def test_variable_effects_round_trip_validation_copy_and_delete_protection():
    original = client.get("/api/nodes/node-sc002/variable-effects").json()
    payload = [
        {"id": "effect-api-enter", "variable_id": "var-route", "operation": "toggle", "value": "ignored", "timing": "enter"},
        {"id": "effect-api-exit", "variable_id": "var-investigated", "operation": "set", "value": "true", "timing": "exit"},
    ]
    saved = client.put("/api/nodes/node-sc002/variable-effects", json=payload)
    assert saved.status_code == 200
    assert [item["sort_order"] for item in saved.json()] == [1, 2]
    assert saved.json()[0]["value"] == ""
    assert client.delete("/api/variables/var-route").status_code == 409

    duplicate_id = "node-effect-duplicate"
    client.delete(f"/api/nodes/{duplicate_id}")
    duplicate = client.post("/api/nodes/node-sc002/duplicate", json={
        "id": duplicate_id, "readable_id": "SC997", "title": "旗標副本", "position_x": 680, "position_y": 390,
    })
    assert duplicate.status_code == 200
    copied = client.get(f"/api/nodes/{duplicate_id}/variable-effects").json()
    assert [(item["variable_id"], item["operation"], item["timing"]) for item in copied] == [
        ("var-route", "toggle", "enter"), ("var-investigated", "set", "exit"),
    ]
    assert client.delete(f"/api/nodes/{duplicate_id}").status_code == 200

    invalid = client.put("/api/nodes/node-sc002/variable-effects", json=[{
        "variable_id": "var-route", "operation": "add", "value": "1", "timing": "exit",
    }])
    assert invalid.status_code == 400
    exported = client.get("/api/projects/project-yumachi/exports/html")
    assert "流程與旗標變更" in exported.text and "investigated_inn" in exported.text
    assert client.put("/api/nodes/node-sc002/variable-effects", json=original).status_code == 200


def test_storyzip_backup_and_safe_restore():
    backup = client.get("/api/projects/project-yumachi/backup")
    assert backup.status_code == 200
    with zipfile.ZipFile(io.BytesIO(backup.content)) as archive:
        assert {"manifest.json", "project.db"}.issubset(set(archive.namelist()))
    restored = client.post(
        "/api/projects/restore",
        files={"file": ("驗收.storyzip", backup.content, "application/zip")},
    )
    assert restored.status_code == 200
    restored_path = Path(restored.json()["restored_path"]).resolve()
    assert RESTORED_PROJECTS.resolve() in restored_path.parents
    assert (restored_path / "manifest.json").is_file()
    shutil.rmtree(restored_path)


def test_automatic_backup_settings_history_and_in_place_restore(tmp_path, monkeypatch):
    backup_root = tmp_path / "backups"
    monkeypatch.setattr(main_module, "BACKUPS_ROOT", backup_root)
    monkeypatch.setattr(main_module, "BACKUP_SETTINGS_FILE", tmp_path / "backup-settings.json")
    monkeypatch.setattr(main_module, "PROJECT_REGISTRY_FILE", tmp_path / "project-registry.json")

    defaults = client.get("/api/backup-settings")
    assert defaults.status_code == 200
    assert defaults.json()["enabled"] is True
    assert defaults.json()["interval_minutes"] == 10
    assert client.put("/api/backup-settings", json={"enabled": True, "interval_minutes": 1, "retention_count": 20}).status_code == 400
    saved_settings = client.put("/api/backup-settings", json={"enabled": True, "interval_minutes": 5, "retention_count": 3})
    assert saved_settings.status_code == 200
    assert saved_settings.json()["retention_count"] == 3

    created_path = None
    try:
        created = client.post("/api/projects", json={"name": "備份復原驗收", "template": "blank", "parent_path": str(tmp_path)})
        assert created.status_code == 200
        project_id = created.json()["id"]
        created_path = Path(created.json()["path"])
        original_graph = client.get(f"/api/projects/{project_id}/graph").json()
        node = original_graph["nodes"][0]

        first = client.post(f"/api/projects/{project_id}/backups?reason=automatic&force=false")
        assert first.status_code == 200
        assert first.json()["created"] is True
        duplicate = client.post(f"/api/projects/{project_id}/backups?reason=automatic&force=false")
        assert duplicate.status_code == 200
        assert duplicate.json()["created"] is False
        assert duplicate.json()["id"] == first.json()["id"]

        changed = {**node, "title": "這段內容之後要復原"}
        assert client.patch(f"/api/nodes/{node['id']}", json=changed).status_code == 200
        manual = client.post(f"/api/projects/{project_id}/backups?reason=manual&force=true")
        assert manual.status_code == 200
        history = client.get(f"/api/projects/{project_id}/backups")
        assert history.status_code == 200
        assert len(history.json()) == 2
        download = client.get(first.json()["download_url"])
        assert download.status_code == 200
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            assert {"manifest.json", "project.db"}.issubset(set(archive.namelist()))

        restored = client.post(f"/api/projects/{project_id}/backups/{first.json()['id']}/restore")
        assert restored.status_code == 200
        restored_graph = client.get(f"/api/projects/{project_id}/graph").json()
        assert restored_graph["nodes"][0]["title"] == node["title"]
        assert restored.json()["safety_backup_id"]
        assert len(client.get(f"/api/projects/{project_id}/backups").json()) == 3

        deleted = client.delete(f"/api/projects/{project_id}/backups/{manual.json()['id']}")
        assert deleted.status_code == 200
        assert len(client.get(f"/api/projects/{project_id}/backups").json()) == 2
    finally:
        client.post("/api/projects/project-yumachi/open")
        if created_path and created_path.is_dir():
            shutil.rmtree(created_path)


def test_desktop_session_detects_unclean_exit_and_clears_recovery_notice(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "DESKTOP_SESSION_FILE", tmp_path / "desktop-session.json")
    monkeypatch.setattr(main_module, "BACKUPS_ROOT", tmp_path / "backups")

    first_session = main_module.begin_desktop_session()
    main_module.heartbeat_desktop_session()
    first_state = json.loads(main_module.DESKTOP_SESSION_FILE.read_text(encoding="utf-8"))
    assert first_state["session_id"] == first_session
    assert first_state["status"] == "open"
    assert first_state["last_seen_at"]

    second_session = main_module.begin_desktop_session()
    recovery = client.get("/api/recovery")
    assert recovery.status_code == 200
    assert recovery.json()["required"] is True
    assert recovery.json()["project_id"] == main_module.ACTIVE_PROJECT_ID
    assert recovery.json()["database_ok"] is True
    assert recovery.json()["backup"] is None

    dismissed = client.post("/api/recovery/dismiss")
    assert dismissed.status_code == 200
    assert client.get("/api/recovery").json()["required"] is False
    main_module.finish_desktop_session(second_session)

    third_session = main_module.begin_desktop_session()
    assert client.get("/api/recovery").json()["required"] is False
    main_module.finish_desktop_session(third_session)


def test_corrupt_project_starts_read_only_and_restores_only_a_validated_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "BACKUPS_ROOT", tmp_path / "backups")
    monkeypatch.setattr(main_module, "PROJECT_REGISTRY_FILE", tmp_path / "project-registry.json")
    project_parent = tmp_path / "專案"
    project_parent.mkdir()
    created_path = None
    preserved_path = None
    try:
        created = client.post("/api/projects", json={
            "name": "損壞復原驗收", "template": "blank", "parent_path": str(project_parent),
        })
        assert created.status_code == 200, created.text
        project_id = created.json()["id"]
        created_path = Path(created.json()["path"]).resolve()
        valid_backup = client.post(f"/api/projects/{project_id}/backups?reason=manual&force=true")
        assert valid_backup.status_code == 200, valid_backup.text

        backup_root = main_module.backup_project_directory(project_id)
        invalid_id = "20991231-235959-deadbeef"
        invalid_archive = backup_root / f"{invalid_id}.storyzip"
        with zipfile.ZipFile(invalid_archive, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"project_id": project_id, "name": "損壞復原驗收"}, ensure_ascii=False))
            archive.writestr("project.db", b"not a sqlite database")
        (backup_root / f"{invalid_id}.json").write_text(json.dumps({
            "id": invalid_id,
            "project_id": project_id,
            "project_name": "損壞復原驗收",
            "created_at": "2099-12-31T23:59:59+08:00",
            "reason": "manual",
            "filename": invalid_archive.name,
        }, ensure_ascii=False), encoding="utf-8")

        assert client.post("/api/projects/project-yumachi/open").status_code == 200
        corrupted_bytes = b"ArcADVtools deliberately corrupted database"
        (created_path / "project.db").write_bytes(corrupted_bytes)

        with pytest.raises(main_module.ProjectDatabaseError, match="完整性檢查"):
            main_module.configure_project(created_path)
        assert main_module.ACTIVE_PROJECT_ID == "project-yumachi"

        main_module.enter_project_safe_mode(created_path, "file is not a database")
        recovery = client.get("/api/recovery")
        assert recovery.status_code == 200
        payload = recovery.json()
        assert payload["required"] is True
        assert payload["safe_mode"] is True
        assert payload["database_ok"] is False
        assert payload["backup"]["id"] == valid_backup.json()["id"]
        assert next(item for item in payload["backups"] if item["id"] == invalid_id)["valid"] is False

        blocked = client.patch("/api/nodes/anything", json={"title": "不應寫入"})
        assert blocked.status_code == 503
        assert client.post(f"/api/projects/{project_id}/backups?reason=manual&force=true").status_code == 503
        assert (created_path / "project.db").read_bytes() == corrupted_bytes

        restored = client.post(f"/api/projects/{project_id}/backups/{valid_backup.json()['id']}/restore")
        assert restored.status_code == 200, restored.text
        restored_payload = restored.json()
        preserved_path = Path(restored_payload["preserved_path"])
        assert restored_payload["safety_backup_id"] == ""
        assert preserved_path.is_dir()
        assert (preserved_path / "project.db").read_bytes() == corrupted_bytes
        assert main_module.PROJECT_SAFE_MODE is None
        graph = client.get(f"/api/projects/{project_id}/graph")
        assert graph.status_code == 200
        assert graph.json()["project"]["name"] == "損壞復原驗收"
    finally:
        if main_module.ACTIVE_PROJECT_ID != "project-yumachi" or main_module.PROJECT_SAFE_MODE is not None:
            main_module.configure_project(main_module.DEFAULT_PROJECT_DIR)
        if created_path and created_path.is_dir():
            shutil.rmtree(created_path)
        if preserved_path and preserved_path.is_dir():
            shutil.rmtree(preserved_path)


def test_create_template_project_switch_and_return_to_sample():
    for stale in PROJECTS_ROOT.glob("自動測試專案*.storyproject"):
        assert PROJECTS_ROOT.resolve() in stale.resolve().parents
        shutil.rmtree(stale)
    templates = client.get("/api/project-templates")
    assert templates.status_code == 200
    assert {"blank", "visual-novel", "mobile-event", "horror"}.issubset({item["id"] for item in templates.json()})
    created = client.post("/api/projects", json={"name": "自動測試專案", "template": "visual-novel"})
    assert created.status_code == 200
    project = created.json()
    connection = sqlite3.connect(Path(project["path"]) / "project.db")
    try:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == SCHEMA_REVISION
    finally:
        connection.close()
    graph = client.get(f"/api/projects/{project['id']}/graph").json()
    assert graph["project"]["name"] == "自動測試專案"
    assert len(graph["nodes"]) == 6
    listing = client.get("/api/projects").json()
    assert next(item for item in listing if item["id"] == project["id"])["active"] is True
    assert client.post("/api/projects/project-yumachi/open").status_code == 200
    created_path = Path(project["path"]).resolve()
    assert PROJECTS_ROOT.resolve() in created_path.parents
    shutil.rmtree(created_path)


def test_create_project_at_custom_location_and_reopen_after_move(tmp_path, monkeypatch):
    registry = tmp_path / "project-registry.json"
    monkeypatch.setattr(main_module, "PROJECT_REGISTRY_FILE", registry)
    project_parent = tmp_path / "創作專案"
    project_parent.mkdir()

    created = client.post("/api/projects", json={
        "name": "可搬移專案", "template": "blank", "parent_path": str(project_parent),
    })
    assert created.status_code == 200, created.text
    project = created.json()
    original_path = Path(project["path"]).resolve()
    assert original_path.parent == project_parent.resolve()
    assert original_path.suffix == ".storyproject"
    assert registry.is_file()

    assert client.post("/api/projects/project-yumachi/open").status_code == 200
    moved_parent = tmp_path / "另一顆磁碟"
    moved_parent.mkdir()
    moved_path = moved_parent / original_path.name
    shutil.move(str(original_path), str(moved_path))

    reopened = client.post("/api/projects/register", json={"path": str(moved_path)})
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["id"] == project["id"]
    assert Path(reopened.json()["path"]).resolve() == moved_path.resolve()
    graph = client.get(f"/api/projects/{project['id']}/graph")
    assert graph.status_code == 200
    assert graph.json()["project"]["name"] == "可搬移專案"
    entries = json.loads(registry.read_text(encoding="utf-8"))["projects"]
    assert entries == [{"id": project["id"], "path": str(moved_path.resolve())}]
    assert client.post("/api/projects/project-yumachi/open").status_code == 200


def test_windows_folder_dialog_preserves_unicode_path(tmp_path, monkeypatch):
    expected = tmp_path / "遊戲專案" / "夏風（暫訂）"

    class DialogResult:
        returncode = 0
        stderr = ""

    def fake_run(*args, **kwargs):
        result_path = Path(kwargs["env"]["ARCADV_DIALOG_RESULT"])
        result_path.write_text(str(expected), encoding="utf-8")
        return DialogResult()

    monkeypatch.setattr(main_module.subprocess, "run", fake_run)
    selected = main_module.run_windows_folder_dialog("選擇資料夾", tmp_path)
    assert selected == str(expected)
    assert "WriteAllText" in main_module.WINDOWS_FOLDER_DIALOG_SCRIPT
    assert "Console]::Write" not in main_module.WINDOWS_FOLDER_DIALOG_SCRIPT


def test_register_project_rejects_invalid_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "PROJECT_REGISTRY_FILE", tmp_path / "project-registry.json")
    invalid = tmp_path / "不是專案.storyproject"
    invalid.mkdir()
    response = client.post("/api/projects/register", json={"path": str(invalid)})
    assert response.status_code == 400
    assert "manifest.json" in response.json()["detail"]


def test_save_use_and_delete_custom_template():
    assert client.post("/api/projects/project-yumachi/open").status_code == 200
    for item in client.get("/api/project-templates").json():
        if item.get("kind") == "custom" and item.get("name") == "自動化骨架":
            assert client.delete(f"/api/project-templates/{item['id']}").status_code == 200
    for stale in PROJECTS_ROOT.glob("自動模板專案*.storyproject"):
        assert PROJECTS_ROOT.resolve() in stale.resolve().parents
        shutil.rmtree(stale)

    saved = client.post("/api/projects/project-yumachi/templates", json={"name": "自動化骨架", "description": "API 測試模板"})
    assert saved.status_code == 200
    template = saved.json()
    assert template["kind"] == "custom"
    assert (template["chapter_count"], template["node_count"]) == (4, 8)
    assert (CUSTOM_TEMPLATES_ROOT / f"{template['id']}.json").is_file()

    created = client.post("/api/projects", json={"name": "自動模板專案", "template": template["id"]})
    assert created.status_code == 200
    project = created.json()
    graph = client.get(f"/api/projects/{project['id']}/graph").json()
    assert (len(graph["chapters"]), len(graph["nodes"]), len(graph["edges"]), len(graph["variables"])) == (4, 8, 9, 2)
    assert all(not item["summary"] and not item["cover_url"] for item in graph["nodes"])
    assert graph["characters"] == [] and graph["locations"] == []
    assert client.get(f"/api/nodes/{graph['nodes'][0]['id']}/document").json()["plain_text"] == ""
    assert client.get(f"/api/projects/{project['id']}/assets").json() == []

    assert client.delete(f"/api/project-templates/{template['id']}").status_code == 200
    assert all(item["id"] != template["id"] for item in client.get("/api/project-templates").json())
    assert client.post("/api/projects/project-yumachi/open").status_code == 200
    created_path = Path(project["path"]).resolve()
    assert PROJECTS_ROOT.resolve() in created_path.parents
    shutil.rmtree(created_path)


def test_legacy_template_upgrade_and_future_version_guard():
    legacy_id = "custom-00000000-0000-4000-8000-000000000001"
    future_id = "custom-00000000-0000-4000-8000-000000000099"
    legacy_path = CUSTOM_TEMPLATES_ROOT / f"{legacy_id}.json"
    future_path = CUSTOM_TEMPLATES_ROOT / f"{future_id}.json"
    created_path = None
    legacy = {
        "id": legacy_id, "name": "舊版測試骨架", "description": "未標版本的舊模板",
        "chapters": [{"key": "old-chapter", "title": "舊章節", "sort_order": 0}],
        "nodes": [{"key": "old-node", "chapter_key": "old-chapter", "readable_id": "SC001", "node_type": "scene", "title": "舊節點", "position_x": 10, "position_y": 20}],
        "edges": [], "variables": [],
    }
    future = {
        "id": future_id, "name": "未來版本骨架", "description": "由較新版本建立",
        "format_version": 99, "chapters": [], "nodes": [], "edges": [], "variables": [],
    }
    legacy_path.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
    future_path.write_text(json.dumps(future, ensure_ascii=False), encoding="utf-8")
    try:
        templates = client.get("/api/project-templates").json()
        upgraded = next(item for item in templates if item["id"] == legacy_id)
        incompatible = next(item for item in templates if item["id"] == future_id)
        assert upgraded["compatible"] is True and upgraded["format_version"] == CUSTOM_TEMPLATE_FORMAT_VERSION
        assert incompatible["compatible"] is False and incompatible["format_version"] == 99
        persisted = json.loads(legacy_path.read_text(encoding="utf-8"))
        assert persisted["format_version"] == CUSTOM_TEMPLATE_FORMAT_VERSION
        assert persisted["name"] == legacy["name"] and persisted["nodes"] == legacy["nodes"]

        created = client.post("/api/projects", json={"name": "舊版模板專案", "template": legacy_id})
        assert created.status_code == 200
        created_path = Path(created.json()["path"]).resolve()
        assert len(client.get(f"/api/projects/{created.json()['id']}/graph").json()["nodes"]) == 1
        assert client.post("/api/projects/project-yumachi/open").status_code == 200

        blocked = client.post("/api/projects", json={"name": "不應建立的未來模板專案", "template": future_id})
        assert blocked.status_code == 400
        assert client.delete(f"/api/project-templates/{future_id}").status_code == 200
    finally:
        client.post("/api/projects/project-yumachi/open")
        for path in (legacy_path, future_path):
            if path.is_file():
                path.unlink()
        if created_path and created_path.is_dir():
            assert PROJECTS_ROOT.resolve() in created_path.parents
            shutil.rmtree(created_path)


def test_google_oauth_client_validation_and_local_storage(tmp_path, monkeypatch):
    client_path = tmp_path / "google-client.json"
    token_path = tmp_path / "google-token.json"
    monkeypatch.setattr(main_module, "GOOGLE_OAUTH_CLIENT_FILE", client_path)
    monkeypatch.setattr(main_module, "GOOGLE_OAUTH_TOKEN_FILE", token_path)

    invalid = client.post(
        "/api/google-sheets/oauth-client",
        files={"file": ("web-client.json", json.dumps({"web": {"client_id": "wrong"}}), "application/json")},
    )
    assert invalid.status_code == 400
    valid_payload = {
        "installed": {
            "client_id": "123456789012-arcadvtoolstest.apps.googleusercontent.com",
            "client_secret": "test-secret",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }
    valid = client.post(
        "/api/google-sheets/oauth-client",
        files={"file": ("desktop-client.json", json.dumps(valid_payload), "application/json")},
    )
    assert valid.status_code == 200
    stored = json.loads(client_path.read_text(encoding="utf-8"))
    assert stored["client_id"] == valid_payload["installed"]["client_id"]
    assert "installed" not in stored


def test_google_sheets_create_and_update_preserve_manual_sheet(tmp_path, monkeypatch):
    spreadsheet_id = "1ArcADVtoolsAutomatedSpreadsheetId987654321"
    state_path = tmp_path / "publish" / "google-sheets.json"
    calls: list[tuple[str, str, dict | None]] = []
    titles = [
        "01_劇情大綱", "02_完整腳本", "03_選項與分支", "04_變數與旗標",
        "05_素材需求", "06_修改資訊", "07_ArcADVtools資料", "99_人工備註",
    ]

    def fake_sheets_request(method, path, access_token, *, payload=None, params=None):
        assert access_token == "access-token"
        calls.append((method, path, payload))
        if method == "POST" and path == "/spreadsheets":
            return {"spreadsheetId": spreadsheet_id}
        if method == "GET":
            return {
                "spreadsheetId": spreadsheet_id,
                "spreadsheetUrl": f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit",
                "properties": {"title": "幽町奇譚｜ArcADVtools 開發資料"},
                "sheets": [{"properties": {"title": title, "sheetId": index + 10}} for index, title in enumerate(titles)],
            }
        return {}

    monkeypatch.setattr(main_module, "load_oauth_client", lambda _: {"client_id": "client", "client_secret": "secret"})
    monkeypatch.setattr(main_module, "load_google_token", lambda _: ({"email": "writer@example.com"}, "refresh-token"))
    monkeypatch.setattr(main_module, "refresh_access_token", lambda _client, _token: "access-token")
    monkeypatch.setattr(main_module, "sheets_api_request", fake_sheets_request)
    monkeypatch.setattr(main_module, "google_publish_state_file", lambda _project_id: state_path)

    created = client.post("/api/projects/project-yumachi/publishes/google-sheets", json={"mode": "create_new"})
    assert created.status_code == 200, created.text
    assert created.json()["created"] is True
    assert created.json()["sheet_count"] == 7
    clear_payload = next(payload for method, path, payload in calls if path.endswith("values:batchClear"))
    assert len(clear_payload["ranges"]) == 7
    assert all("99_人工備註" not in item for item in clear_payload["ranges"])
    values_payload = next(payload for method, path, payload in calls if path.endswith("values:batchUpdate"))
    assert values_payload["valueInputOption"] == "RAW"
    assert len(values_payload["data"]) == 8
    assert any("99_人工備註" in item["range"] for item in values_payload["data"])
    assert json.loads(state_path.read_text(encoding="utf-8"))["spreadsheet_id"] == spreadsheet_id

    calls.clear()
    updated = client.post(
        "/api/projects/project-yumachi/publishes/google-sheets",
        json={"mode": "update_existing", "spreadsheet_id": f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit#gid=0"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["created"] is False
    update_values = next(payload for method, path, payload in calls if path.endswith("values:batchUpdate"))
    assert len(update_values["data"]) == 7
    assert all("99_人工備註" not in item["range"] for item in update_values["data"])


def test_google_sheets_update_renames_legacy_metadata_sheet(tmp_path, monkeypatch):
    spreadsheet_id = "1LegacyArcNoteSpreadsheetId0123456789"
    titles = ["01_劇情大綱", "02_完整腳本", "03_選項與分支", "04_變數與旗標", "05_素材需求", "06_修改資訊", "07_ArcNote資料", "99_人工備註"]
    calls: list[tuple[str, str, dict | None]] = []

    def fake_sheets_request(method, path, access_token, *, payload=None, params=None):
        calls.append((method, path, payload))
        if method == "GET":
            return {
                "spreadsheetId": spreadsheet_id,
                "spreadsheetUrl": f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit",
                "properties": {"title": "幽町奇譚"},
                "sheets": [{"properties": {"title": title, "sheetId": index + 10}} for index, title in enumerate(titles)],
            }
        return {}

    monkeypatch.setattr(main_module, "load_oauth_client", lambda _: {"client_id": "client", "client_secret": "secret"})
    monkeypatch.setattr(main_module, "load_google_token", lambda _: ({"email": "writer@example.com"}, "refresh-token"))
    monkeypatch.setattr(main_module, "refresh_access_token", lambda _client, _token: "access-token")
    monkeypatch.setattr(main_module, "sheets_api_request", fake_sheets_request)
    monkeypatch.setattr(main_module, "google_publish_state_file", lambda _project_id: tmp_path / "google-sheets.json")

    response = client.post("/api/projects/project-yumachi/publishes/google-sheets", json={"mode": "update_existing", "spreadsheet_id": spreadsheet_id})
    assert response.status_code == 200, response.text
    batch_requests = [payload["requests"] for method, path, payload in calls if path.endswith(":batchUpdate") and not path.endswith("values:batchUpdate")]
    assert batch_requests[0] == [{"updateSheetProperties": {"properties": {"sheetId": 16, "title": "07_ArcADVtools資料"}, "fields": "title"}}]
    assert not any("addSheet" in request for requests in batch_requests for request in requests)
