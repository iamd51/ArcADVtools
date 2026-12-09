from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT))
from backend.app.migrations import migrate_database


PROJECT_ID = "project-performance"
NODE_COUNT = 200
ASSET_COUNT = 500
CHAPTER_COUNT = 10


def validate_data_root(value: str) -> Path:
    root = Path(value).expanduser().resolve()
    repository_root = Path(__file__).resolve().parents[2]
    if root.parent != repository_root or not root.name.startswith(".performance-data-"):
        raise ValueError(f"Refusing to prepare unexpected performance data path: {root}")
    return root


def reset_asset_directories(project_dir: Path) -> tuple[Path, Path, Path]:
    paths = tuple(project_dir / "assets" / name for name in ("originals", "web", "thumbnails"))
    for path in paths:
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True)
    return paths


def create_image_templates(project_dir: Path) -> tuple[list[Path], list[Path]]:
    template_root = project_dir / ".performance-image-templates"
    template_root.mkdir()
    web_templates: list[Path] = []
    thumbnail_templates: list[Path] = []
    for index in range(20):
        color = ((37 * index + 35) % 190 + 35, (71 * index + 45) % 170 + 45, (113 * index + 55) % 160 + 45)
        image = Image.new("RGB", (320, 180), color)
        draw = ImageDraw.Draw(image)
        draw.rectangle((12, 12, 308, 168), outline=(245, 248, 252), width=3)
        draw.text((24, 24), f"ArcADVtools PERF {index + 1:02d}", fill=(255, 255, 255))
        web_path = template_root / f"web-{index:02d}.png"
        thumbnail_path = template_root / f"thumb-{index:02d}.png"
        image.save(web_path, optimize=True)
        image.resize((160, 90), Image.Resampling.LANCZOS).save(thumbnail_path, optimize=True)
        web_templates.append(web_path)
        thumbnail_templates.append(thumbnail_path)
    return web_templates, thumbnail_templates


def clear_project(connection: sqlite3.Connection) -> None:
    for table in (
        "node_revisions", "attachments", "asset_usages", "assets", "variable_effects", "node_characters",
        "script_blocks", "node_documents", "story_edges", "story_nodes", "chapters",
        "characters", "locations", "variables",
    ):
        connection.execute(f"DELETE FROM {table}")


def seed_database(project_dir: Path) -> None:
    database_path = project_dir / "project.db"
    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys=ON")
    now = datetime.now(timezone.utc).isoformat()
    prefixes = {
        "scene": "SC", "choice": "CH", "condition": "IF", "battle": "BT", "minigame": "MG",
        "cutscene": "CS", "junction": "JN", "ending": "ED", "note": "NT",
    }
    node_types = tuple(prefixes)
    counters = {node_type: 0 for node_type in node_types}

    with connection:
        clear_project(connection)
        connection.execute("DELETE FROM projects")
        connection.execute(
            "INSERT INTO projects (id, name, description, language, settings_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (PROJECT_ID, "大型專案效能測試", "200 個節點與 500 張縮圖的可重複正式版驗收資料。", "zh-TW", "{}", now, now),
        )
        connection.executemany(
            "INSERT INTO chapters (id, project_id, title, summary, sort_order, status) VALUES (?, ?, ?, ?, ?, ?)",
            [(f"perf-chapter-{index + 1:02d}", PROJECT_ID, f"第 {index + 1:02d} 章", "大型專案章節", index, "in_progress") for index in range(CHAPTER_COUNT)],
        )

        nodes = []
        node_type_by_index: list[str] = []
        documents = []
        scripts = []
        for index in range(NODE_COUNT):
            node_type = node_types[index % len(node_types)]
            node_type_by_index.append(node_type)
            counters[node_type] += 1
            readable_id = f"{prefixes[node_type]}{counters[node_type]:03d}"
            node_id = f"perf-node-{index + 1:04d}"
            title = f"大型流程節點 {index + 1:03d}"
            summary = f"第 {index + 1:03d} 個效能測試節點，包含可搜尋摘要與畫布資料。"
            cover_url = f"/project-assets/perf-asset-{index + 1:04d}.png"
            nodes.append((
                node_id, f"perf-chapter-{index // 20 + 1:02d}", readable_id, node_type, title, summary,
                "驗證大型專案仍能順暢操作。", ("draft", "in_progress", "review", "final")[index % 4],
                (index % 20) * 300, (index // 20) * 220, f"效能地點 {index % 30 + 1:02d}",
                ("清晨", "白天", "黃昏", "深夜")[index % 4], f"角色 {index % 20 + 1:02d}",
                "大型專案自動產生資料。", cover_url, "flag_01 == true" if node_type == "condition" else "",
            ))
            plain_text = f"大型專案正文 {index + 1:03d}。關鍵字-{index + 1:04d}，用於全專案搜尋效能驗證。"
            tiptap = json.dumps({"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": plain_text}]}]}, ensure_ascii=False, separators=(",", ":"))
            documents.append((node_id, tiptap, plain_text, now))
            scripts.extend([
                (f"perf-script-{index + 1:04d}-1", node_id, 1, "NARRATION", "", f"場景 {index + 1:03d} 開始。", "", "", "", "", ""),
                (f"perf-script-{index + 1:04d}-2", node_id, 2, "TALK", f"角色 {index % 20 + 1:02d}", f"這是第 {index + 1:03d} 個節點。", "平靜", "", f"效能地點 {index % 30 + 1:02d}", "環境音", ""),
            ])

        connection.executemany(
            "INSERT INTO story_nodes (id, chapter_id, readable_id, node_type, title, summary, purpose, status, position_x, position_y, location, time, characters, developer_notes, cover_url, condition_expression) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            nodes,
        )
        connection.executemany(
            "INSERT INTO node_documents (node_id, tiptap_json, plain_text, updated_at) VALUES (?, ?, ?, ?)",
            documents,
        )
        connection.executemany(
            "INSERT INTO script_blocks (id, node_id, sort_order, block_type, speaker, text, expression, command, background, sound, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            scripts,
        )

        edges = []
        for index, source_type in enumerate(node_type_by_index):
            if source_type in {"ending", "note"}:
                continue
            targets = [candidate for candidate in range(index + 1, NODE_COUNT) if node_type_by_index[candidate] != "note"][:2]
            if not targets:
                continue
            edges.append((f"perf-edge-{index + 1:04d}", f"perf-node-{index + 1:04d}", f"perf-node-{targets[0] + 1:04d}", "下一段", "normal", ""))
            if index % 3 == 0 and len(targets) > 1:
                edges.append((f"perf-branch-{index + 1:04d}", f"perf-node-{index + 1:04d}", f"perf-node-{targets[1] + 1:04d}", "支線", "condition", "flag_01 == true"))
        connection.executemany(
            "INSERT INTO story_edges (id, source_node_id, target_node_id, label, edge_type, condition_expression) VALUES (?, ?, ?, ?, ?, ?)",
            edges,
        )

        connection.executemany(
            "INSERT INTO characters (id, project_id, name, role, description, notes, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(f"perf-character-{index + 1:02d}", PROJECT_ID, f"角色 {index + 1:02d}", "主要角色" if index < 5 else "配角", "大型專案角色資料", "", "in_progress") for index in range(20)],
        )
        connection.executemany(
            "INSERT INTO locations (id, project_id, name, region, description, notes, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(f"perf-location-{index + 1:02d}", PROJECT_ID, f"效能地點 {index + 1:02d}", f"區域 {index // 10 + 1}", "大型專案地點資料", "", "in_progress") for index in range(30)],
        )
        connection.executemany(
            "UPDATE story_nodes SET location_id = ? WHERE id = ?",
            [(f"perf-location-{index % 30 + 1:02d}", f"perf-node-{index + 1:04d}") for index in range(NODE_COUNT)],
        )
        connection.executemany(
            "INSERT INTO node_characters (node_id, character_id, sort_order) VALUES (?, ?, ?)",
            [(f"perf-node-{index + 1:04d}", f"perf-character-{index % 20 + 1:02d}", 1) for index in range(NODE_COUNT)],
        )
        connection.executemany(
            "INSERT INTO variables (id, project_id, name, data_type, initial_value, description) VALUES (?, ?, ?, ?, ?, ?)",
            [(f"perf-variable-{index + 1:02d}", PROJECT_ID, f"flag_{index + 1:02d}", "boolean", "false", "大型專案旗標") for index in range(20)],
        )
        connection.executemany(
            "INSERT INTO variable_effects (id, node_id, variable_id, sort_order, operation, value, timing) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(f"perf-effect-{index + 1:04d}", f"perf-node-{index + 1:04d}", f"perf-variable-{index % 20 + 1:02d}", 1, "set", "true", "exit") for index in range(NODE_COUNT)],
        )

        assets = []
        usages = []
        for index in range(ASSET_COUNT):
            number = index + 1
            asset_id = f"perf-asset-{number:04d}"
            filename = f"perf-asset-{number:04d}.png"
            assets.append((
                asset_id, PROJECT_ID, ("scene", "character", "location", "prop")[index % 4], f"效能素材 {number:04d}",
                f"assets/originals/{filename}", f"assets/web/{filename}", f"assets/thumbnails/{filename}",
                "image/png", 320, 180, hashlib.sha256(asset_id.encode()).hexdigest(), "ready",
                '{"version":1,"items":[],"updated_at":""}',
            ))
            usages.append((
                f"perf-usage-{number:04d}", asset_id, "story_node", f"perf-node-{index % NODE_COUNT + 1:04d}",
                "cover" if index < NODE_COUNT else "body_inline", "",
            ))
        connection.executemany(
            "INSERT INTO assets (id, project_id, kind, name, relative_path, web_path, thumbnail_path, mime_type, width, height, hash, status, annotation_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            assets,
        )
        connection.executemany(
            "INSERT INTO asset_usages (id, asset_id, entity_type, entity_id, usage_role, caption) VALUES (?, ?, ?, ?, ?, ?)",
            usages,
        )
    connection.close()


def copy_asset_files(project_dir: Path) -> None:
    originals, web, thumbnails = reset_asset_directories(project_dir)
    web_templates, thumbnail_templates = create_image_templates(project_dir)
    try:
        for index in range(ASSET_COUNT):
            filename = f"perf-asset-{index + 1:04d}.png"
            web_template = web_templates[index % len(web_templates)]
            thumbnail_template = thumbnail_templates[index % len(thumbnail_templates)]
            shutil.copyfile(web_template, originals / filename)
            shutil.copyfile(web_template, web / filename)
            shutil.copyfile(thumbnail_template, thumbnails / filename)
    finally:
        shutil.rmtree(project_dir / ".performance-image-templates")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-root", required=True)
    args = parser.parse_args()
    data_root = validate_data_root(args.data_root)
    source = Path(__file__).resolve().parents[2] / "sample-project" / "幽町奇譚.storyproject"
    project_dir = data_root / "projects" / "大型專案效能測試.storyproject"
    if data_root.exists():
        shutil.rmtree(data_root)
    project_dir.parent.mkdir(parents=True)
    shutil.copytree(source, project_dir)
    migrate_database(project_dir / "project.db")
    seed_database(project_dir)
    copy_asset_files(project_dir)

    manifest_path = project_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["project_id"] = PROJECT_ID
    manifest["name"] = "大型專案效能測試"
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (data_root / ".storyplanner-active.json").write_text(json.dumps({"path": str(project_dir)}, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"project": str(project_dir), "nodes": NODE_COUNT, "assets": ASSET_COUNT}, ensure_ascii=False))


if __name__ == "__main__":
    main()
