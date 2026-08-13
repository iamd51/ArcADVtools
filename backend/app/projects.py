from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from .migrations import SCHEMA_REVISION, migrate_database, update_manifest_schema
from .models import Chapter, Character, Location, Project, StoryEdge, StoryNode, Variable, VariableEffect
from .resource_links import backfill_project_resource_links


TEMPLATES = {
    "blank": {"name": "空白專案", "description": "只有開場與結尾，從零開始規劃。"},
    "visual-novel": {"name": "視覺小說", "description": "對話、選項與雙結局的基本分支。"},
    "mobile-event": {"name": "手遊活動劇情", "description": "序章、活動關卡與收尾的線性骨架。"},
    "horror": {"name": "恐怖探索", "description": "調查、道具條件與多結局流程。"},
}

CUSTOM_TEMPLATES_ROOT = Path(os.environ.get("ARCADV_DATA_ROOT", str(Path(__file__).resolve().parents[2]))).expanduser().resolve() / "templates"
CUSTOM_TEMPLATES_ROOT.mkdir(parents=True, exist_ok=True)
CUSTOM_TEMPLATE_FORMAT_VERSION = 2
CUSTOM_TEMPLATE_MINIMUM_APP_VERSION = "0.1.0"


class UnsupportedTemplateVersion(ValueError):
    pass


def custom_template_path(template_id: str) -> Path | None:
    if not re.fullmatch(r"custom-[0-9a-f-]{36}", template_id):
        return None
    path = (CUSTOM_TEMPLATES_ROOT / f"{template_id}.json").resolve()
    return path if path.parent == CUSTOM_TEMPLATES_ROOT.resolve() else None


def write_template_data(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def upgrade_custom_template_data(data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    raw_version = data.get("format_version", 0)
    if isinstance(raw_version, bool) or not isinstance(raw_version, int) or raw_version < 0:
        raise ValueError("Invalid custom template format version")
    if raw_version > CUSTOM_TEMPLATE_FORMAT_VERSION:
        raise UnsupportedTemplateVersion(
            f"模板格式 v{raw_version} 需要較新的敘事工坊；目前僅支援 v{CUSTOM_TEMPLATE_FORMAT_VERSION}"
        )
    changed = False
    if raw_version == 0:
        data["format_version"] = 1
        data.setdefault("minimum_app_version", CUSTOM_TEMPLATE_MINIMUM_APP_VERSION)
        data.setdefault("edges", [])
        data.setdefault("variables", [])
        changed = True
        raw_version = 1
    if raw_version == 1:
        data["format_version"] = 2
        data.setdefault("variable_effects", [])
        changed = True
    if not isinstance(data.get("chapters"), list) or not isinstance(data.get("nodes"), list):
        raise ValueError("Custom template is missing chapters or nodes")
    if not isinstance(data.get("edges", []), list) or not isinstance(data.get("variables", []), list) or not isinstance(data.get("variable_effects", []), list):
        raise ValueError("Custom template routes or variables are invalid")
    return data, changed


def read_custom_template(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("id") != path.stem:
        raise ValueError("Custom template identity does not match its filename")
    data, changed = upgrade_custom_template_data(data)
    if changed:
        write_template_data(path, data)
    return data


def template_summary(data: dict[str, Any], *, compatible: bool = True, error: str = "") -> dict[str, Any]:
    chapters = data.get("chapters", [])
    nodes = data.get("nodes", [])
    return {
        "id": data["id"],
        "name": data.get("name", data["id"]),
        "description": data.get("description", ""),
        "kind": "custom",
        "created_at": data.get("created_at", ""),
        "source_project_name": data.get("source_project_name", ""),
        "chapter_count": len(chapters) if isinstance(chapters, list) else 0,
        "node_count": len(nodes) if isinstance(nodes, list) else 0,
        "format_version": data.get("format_version", 0),
        "compatible": compatible,
        "compatibility_error": error,
    }


def list_project_templates() -> list[dict[str, Any]]:
    templates = [{"id": template_id, **details, "kind": "built_in", "format_version": CUSTOM_TEMPLATE_FORMAT_VERSION, "compatible": True} for template_id, details in TEMPLATES.items()]
    for path in sorted(CUSTOM_TEMPLATES_ROOT.glob("custom-*.json")):
        if custom_template_path(path.stem) is None:
            continue
        try:
            templates.append(template_summary(read_custom_template(path)))
        except UnsupportedTemplateVersion as exc:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("id") == path.stem:
                    templates.append(template_summary(data, compatible=False, error=str(exc)))
            except (OSError, json.JSONDecodeError):
                pass
        except (OSError, json.JSONDecodeError, ValueError):
            continue
    return templates


def save_custom_template(graph: dict[str, Any], name: str, description: str) -> dict[str, Any]:
    normalized = name.strip()
    if not normalized or len(normalized) > 80:
        raise ValueError("Template name must be 1-80 characters")
    if any(item["name"].casefold() == normalized.casefold() for item in list_project_templates()):
        raise ValueError("Template name already exists")

    template_id = f"custom-{uuid.uuid4()}"
    chapter_ids = {item["id"] for item in graph["chapters"]}
    node_ids = {item["id"] for item in graph["nodes"]}
    data = {
        "id": template_id,
        "name": normalized,
        "description": description.strip()[:240],
        "kind": "custom",
        "format_version": CUSTOM_TEMPLATE_FORMAT_VERSION,
        "minimum_app_version": CUSTOM_TEMPLATE_MINIMUM_APP_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_project_id": graph["project"]["id"],
        "source_project_name": graph["project"]["name"],
        "chapters": [{
            "key": item["id"], "title": item["title"], "summary": item.get("summary", ""), "sort_order": item.get("sort_order", 0),
        } for item in graph["chapters"]],
        "nodes": [{
            "key": item["id"], "chapter_key": item["chapter_id"], "readable_id": item["readable_id"],
            "node_type": item["node_type"], "title": item["title"], "position_x": item.get("position_x", 0),
            "position_y": item.get("position_y", 0), "condition_expression": item.get("condition_expression", ""),
        } for item in graph["nodes"] if item["chapter_id"] in chapter_ids],
        "edges": [{
            "source_key": item["source_node_id"], "target_key": item["target_node_id"], "label": item.get("label", ""),
            "edge_type": item.get("edge_type", "normal"), "condition_expression": item.get("condition_expression", ""),
        } for item in graph["edges"] if item["source_node_id"] in node_ids and item["target_node_id"] in node_ids],
        "variables": [{
            "key": item["id"], "name": item["name"], "data_type": item.get("data_type", "boolean"),
            "initial_value": item.get("initial_value", "false"), "description": item.get("description", ""),
        } for item in graph.get("variables", [])],
        "variable_effects": [{
            "node_key": item["node_id"], "variable_key": item["variable_id"],
            "sort_order": item.get("sort_order", 0), "operation": item.get("operation", "set"),
            "value": item.get("value", ""), "timing": item.get("timing", "exit"),
        } for item in graph.get("variable_effects", []) if item.get("node_id") in node_ids],
    }
    path = CUSTOM_TEMPLATES_ROOT / f"{template_id}.json"
    write_template_data(path, data)
    return next(item for item in list_project_templates() if item["id"] == template_id)


def load_custom_template(template_id: str) -> dict[str, Any] | None:
    path = custom_template_path(template_id)
    if not path or not path.is_file():
        return None
    try:
        return read_custom_template(path)
    except UnsupportedTemplateVersion:
        raise
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def delete_custom_template(template_id: str) -> bool:
    path = custom_template_path(template_id)
    if not path or not path.is_file():
        return False
    path.unlink()
    return True


def safe_folder_name(name: str) -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", name).strip(" .-")
    return value[:60] or "未命名專案"


def write_manifest(path: Path, project_id: str, name: str, template: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    manifest = {
        "project_id": project_id,
        "name": name,
        "format_version": "0.1",
        "schema_version": 1,
        "schema_revision": SCHEMA_REVISION,
        "minimum_app_version": "0.1.0",
        "language": "zh-TW",
        "created_at": now,
        "last_opened_at": now,
        "template": template,
        "export_profile": "development",
    }
    (path / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def seed_template(session: Session, project_id: str, name: str, template: str) -> None:
    session.add(Project(id=project_id, name=name, description=TEMPLATES[template]["description"]))
    session.flush()
    chapter_titles = {
        "blank": ["第一章", "結局"],
        "visual-novel": ["第一章　相遇", "第二章　抉擇", "結局"],
        "mobile-event": ["序章", "活動篇", "結局"],
        "horror": ["序章", "第一章　調查", "結局"],
    }[template]
    chapters = [Chapter(id=f"chapter-{index + 1}", project_id=project_id, title=title, sort_order=index, status="draft") for index, title in enumerate(chapter_titles)]
    session.add_all(chapters)
    session.flush()

    if template == "visual-novel":
        nodes = [
            StoryNode(id="node-sc001", chapter_id="chapter-1", readable_id="SC001", node_type="scene", title="初次相遇", summary="兩名角色在放學後第一次正式交談。", status="draft", characters="主角、同學", position_x=80, position_y=210),
            StoryNode(id="node-ch001", chapter_id="chapter-2", readable_id="CH001", node_type="choice", title="如何回應", summary="選擇坦率回答或轉移話題。", status="draft", position_x=360, position_y=210),
            StoryNode(id="node-sc010", chapter_id="chapter-2", readable_id="SC010", node_type="scene", title="坦率回答", summary="關係向前一步。", status="draft", position_x=650, position_y=100),
            StoryNode(id="node-sc011", chapter_id="chapter-2", readable_id="SC011", node_type="scene", title="轉移話題", summary="錯過了解彼此的機會。", status="draft", position_x=650, position_y=340),
            StoryNode(id="node-ed01", chapter_id="chapter-3", readable_id="ED01", node_type="ending", title="新的約定", summary="兩人約好下次再見。", status="draft", position_x=930, position_y=100),
            StoryNode(id="node-ed02", chapter_id="chapter-3", readable_id="ED02", node_type="ending", title="擦肩而過", summary="對話停在禮貌的距離。", status="draft", position_x=930, position_y=340),
        ]
        edges = [("e1", "node-sc001", "node-ch001", ""), ("e2", "node-ch001", "node-sc010", "坦率回答"), ("e3", "node-ch001", "node-sc011", "轉移話題"), ("e4", "node-sc010", "node-ed01", ""), ("e5", "node-sc011", "node-ed02", "")]
        variables = [Variable(id="var-affection", project_id=project_id, name="affection", data_type="integer", initial_value="0", description="角色好感度。")]
        variable_effects = [("node-sc010", "var-affection", "add", "1", "exit")]
    elif template == "mobile-event":
        nodes = [
            StoryNode(id="node-sc001", chapter_id="chapter-1", readable_id="SC001", node_type="scene", title="活動序章", summary="介紹本次活動主題與參與角色。", status="draft", position_x=80, position_y=210),
            StoryNode(id="node-sc010", chapter_id="chapter-2", readable_id="BT001", node_type="battle", title="活動關卡", summary="事件發生並提出本次關卡目標。", status="draft", position_x=390, position_y=210),
            StoryNode(id="node-sc020", chapter_id="chapter-2", readable_id="CS001", node_type="cutscene", title="高潮演出", summary="解決活動篇的主要危機。", status="draft", position_x=700, position_y=210),
            StoryNode(id="node-ed01", chapter_id="chapter-3", readable_id="ED01", node_type="ending", title="活動收尾", summary="發放獎勵並預告後續。", status="draft", position_x=1010, position_y=210),
        ]
        edges = [("e1", "node-sc001", "node-sc010", ""), ("e2", "node-sc010", "node-sc020", ""), ("e3", "node-sc020", "node-ed01", "")]
        variables = [Variable(id="var-event-clear", project_id=project_id, name="event_clear", data_type="boolean", initial_value="false", description="活動關卡是否完成。")]
        variable_effects = [("node-sc020", "var-event-clear", "set", "true", "exit")]
    elif template == "horror":
        nodes = [
            StoryNode(id="node-sc001", chapter_id="chapter-1", readable_id="SC001", node_type="scene", title="抵達現場", summary="主角在入夜後抵達調查地點。", status="draft", position_x=70, position_y=210),
            StoryNode(id="node-ch001", chapter_id="chapter-2", readable_id="CH001", node_type="choice", title="調查方向", summary="選擇搜索室內或前往森林。", status="draft", position_x=340, position_y=210),
            StoryNode(id="node-sc010", chapter_id="chapter-2", readable_id="MG001", node_type="minigame", title="搜索室內", summary="取得一件用途不明的舊物。", status="draft", position_x=620, position_y=80),
            StoryNode(id="node-sc011", chapter_id="chapter-2", readable_id="SC011", node_type="scene", title="前往森林", summary="聽見有人在黑暗中呼喚。", status="draft", position_x=620, position_y=340),
            StoryNode(id="node-if001", chapter_id="chapter-2", readable_id="IF001", node_type="condition", title="持有舊物", summary="判斷是否取得關鍵道具。", condition_expression="has_relic == true", status="draft", position_x=890, position_y=150),
            StoryNode(id="node-ed01", chapter_id="chapter-3", readable_id="ED01", node_type="ending", title="逃出生天", summary="帶著真相離開調查地點。", status="draft", position_x=1140, position_y=90),
            StoryNode(id="node-ed02", chapter_id="chapter-3", readable_id="ED02", node_type="ending", title="留在黑暗中", summary="成為下一個失蹤者。", status="draft", position_x=1140, position_y=340),
        ]
        edges = [("e1", "node-sc001", "node-ch001", ""), ("e2", "node-ch001", "node-sc010", "搜索室內"), ("e3", "node-ch001", "node-sc011", "前往森林"), ("e4", "node-sc010", "node-if001", ""), ("e5", "node-if001", "node-ed01", "持有"), ("e6", "node-sc011", "node-ed02", "")]
        variables = [Variable(id="var-relic", project_id=project_id, name="has_relic", data_type="boolean", initial_value="false", description="是否取得關鍵舊物。")]
        variable_effects = [("node-sc010", "var-relic", "set", "true", "exit")]
    else:
        nodes = [
            StoryNode(id="node-sc001", chapter_id="chapter-1", readable_id="SC001", node_type="scene", title="開場", summary="從這裡開始撰寫故事。", status="draft", position_x=180, position_y=210),
            StoryNode(id="node-ed01", chapter_id="chapter-2", readable_id="ED01", node_type="ending", title="結尾", summary="故事的第一個結局。", status="draft", position_x=620, position_y=210),
        ]
        edges = [("e1", "node-sc001", "node-ed01", "")]
        variables = []
        variable_effects = []

    session.add_all(nodes)
    session.flush()
    session.add_all([StoryEdge(id=edge_id, source_node_id=source, target_node_id=target, label=label, edge_type="choice" if label else "normal", condition_expression="") for edge_id, source, target, label in edges])
    session.add_all(variables)
    session.add_all([VariableEffect(
        id=f"effect-{uuid.uuid4()}", node_id=node_id, variable_id=variable_id,
        sort_order=index + 1, operation=operation, value=value, timing=timing,
    ) for index, (node_id, variable_id, operation, value, timing) in enumerate(variable_effects)])
    character_names = sorted({name.strip() for node in nodes for name in node.characters.split("、") if name.strip()})
    location_names = sorted({node.location.strip() for node in nodes if node.location.strip()})
    session.add_all([Character(id=f"character-{uuid.uuid4()}", project_id=project_id, name=value, role="", status="draft") for value in character_names])
    session.add_all([Location(id=f"location-{uuid.uuid4()}", project_id=project_id, name=value, region="", status="draft") for value in location_names])
    session.flush()
    backfill_project_resource_links(session, project_id)
    session.commit()


def seed_custom_template(session: Session, project_id: str, name: str, template: dict[str, Any]) -> None:
    chapters_data = sorted(template.get("chapters", []), key=lambda item: item.get("sort_order", 0))
    if not chapters_data:
        raise ValueError("Custom template has no chapters")
    session.add(Project(id=project_id, name=name, description=template.get("description", "")))
    session.flush()

    chapter_map = {item["key"]: f"chapter-{uuid.uuid4()}" for item in chapters_data}
    chapters = [Chapter(
        id=chapter_map[item["key"]], project_id=project_id, title=item.get("title", "新章節"),
        summary=item.get("summary", ""), sort_order=index, status="draft",
    ) for index, item in enumerate(chapters_data)]
    session.add_all(chapters)
    session.flush()

    nodes_data = [item for item in template.get("nodes", []) if item.get("chapter_key") in chapter_map]
    node_map = {item["key"]: f"node-{uuid.uuid4()}" for item in nodes_data}
    nodes = [StoryNode(
        id=node_map[item["key"]], chapter_id=chapter_map[item["chapter_key"]],
        readable_id=item.get("readable_id", "SC001"), node_type=item.get("node_type", "scene"),
        title=item.get("title", "未命名節點"), summary="", purpose="", status="draft",
        position_x=int(item.get("position_x", 0)), position_y=int(item.get("position_y", 0)),
        location="", time="", characters="", developer_notes="", cover_url="",
        condition_expression=item.get("condition_expression", ""),
    ) for item in nodes_data]
    session.add_all(nodes)
    session.flush()

    edges = [StoryEdge(
        id=f"edge-{uuid.uuid4()}", source_node_id=node_map[item["source_key"]], target_node_id=node_map[item["target_key"]],
        label=item.get("label", ""), edge_type=item.get("edge_type", "normal"),
        condition_expression=item.get("condition_expression", ""),
    ) for item in template.get("edges", []) if item.get("source_key") in node_map and item.get("target_key") in node_map]
    session.add_all(edges)
    variables_data = template.get("variables", [])
    variable_map = {str(item.get("key") or item.get("name") or index): f"var-{uuid.uuid4()}" for index, item in enumerate(variables_data)}
    session.add_all([Variable(
        id=variable_map[str(item.get("key") or item.get("name") or index)], project_id=project_id, name=item.get("name", "variable"),
        data_type=item.get("data_type", "boolean"), initial_value=item.get("initial_value", "false"),
        description=item.get("description", ""),
    ) for index, item in enumerate(variables_data)])
    session.flush()
    session.add_all([VariableEffect(
        id=f"effect-{uuid.uuid4()}", node_id=node_map[item["node_key"]], variable_id=variable_map[item["variable_key"]],
        sort_order=int(item.get("sort_order", index + 1)), operation=item.get("operation", "set"),
        value=item.get("value", ""), timing=item.get("timing", "exit"),
    ) for index, item in enumerate(template.get("variable_effects", []))
        if item.get("node_key") in node_map and item.get("variable_key") in variable_map])
    session.commit()


def create_project(projects_root: Path, name: str, template: str) -> tuple[Path, str]:
    custom_template = None if template in TEMPLATES else load_custom_template(template)
    if template not in TEMPLATES and not custom_template:
        raise ValueError("Unknown template")
    projects_root.mkdir(parents=True, exist_ok=True)
    base = safe_folder_name(name)
    path = projects_root / f"{base}.storyproject"
    suffix = 2
    while path.exists():
        path = projects_root / f"{base}-{suffix}.storyproject"
        suffix += 1
    for folder in ("assets/originals", "assets/web", "assets/thumbnails", "attachments", "exports"):
        (path / folder).mkdir(parents=True, exist_ok=True)
    project_id = f"project-{uuid.uuid4()}"
    write_manifest(path, project_id, name.strip() or "未命名專案", template)
    local_engine = create_engine(f"sqlite:///{(path / 'project.db').as_posix()}")
    try:
        migrate_database(path / "project.db")
        update_manifest_schema(path, SCHEMA_REVISION)
        event.listen(local_engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
        with Session(local_engine) as session:
            if custom_template:
                seed_custom_template(session, project_id, name.strip() or "未命名專案", custom_template)
            else:
                seed_template(session, project_id, name.strip() or "未命名專案", template)
    except Exception:
        local_engine.dispose()
        import shutil
        shutil.rmtree(path)
        raise
    local_engine.dispose()
    return path, project_id
