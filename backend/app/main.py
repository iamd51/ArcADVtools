from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import math
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from PIL import Image, ImageOps
from sqlalchemy import create_engine, event, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from .google_sheets import (
    GoogleSheetsError,
    atomic_json_write,
    authorization_url,
    exchange_authorization_code,
    load_google_token,
    load_json,
    load_oauth_client,
    normalize_spreadsheet_id,
    pkce_pair,
    refresh_access_token,
    revoke_token,
    save_google_token,
    save_oauth_client,
    sheets_api_request,
)
from .migrations import SCHEMA_REVISION, migrate_database, update_manifest_schema
from .models import Attachment, Asset, AssetUsage, Chapter, Character, Location, NodeCharacter, NodeDocument, NodeRevision, Project, ScriptBlock, StoryEdge, StoryNode, Variable, VariableEffect, now_iso
from .projects import create_project, delete_custom_template, list_project_templates, save_custom_template
from .resource_links import parse_character_names
from .seed import PROJECT_ID as SEED_PROJECT_ID, seed_database
from .story_import import MermaidParseError, parse_story_document
from .story_layout import layered_layout
from .agent_edits import ChangeError, plan_changes
from .mcp_server import McpServer


BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])).resolve()
ROOT = Path(os.environ.get("ARCADV_DATA_ROOT", str(BUNDLE_ROOT))).expanduser().resolve()
DEFAULT_PROJECT_DIR = ROOT / "sample-project" / "幽町奇譚.storyproject"
PROJECTS_ROOT = ROOT / "projects"
RESTORED_PROJECTS = ROOT / "restored-projects"
BACKUPS_ROOT = ROOT / "backups"
FIGMA_PUBLISH_ROOT = ROOT / "figma-publish"
FIGMA_LATEST_FILE = FIGMA_PUBLISH_ROOT / "latest.json"
ACTIVE_STATE_FILE = ROOT / ".storyplanner-active.json"
PROJECT_REGISTRY_FILE = ROOT / ".storyplanner-projects.json"
BACKUP_SETTINGS_FILE = ROOT / ".storyplanner-backup-settings.json"
MCP_SETTINGS_FILE = ROOT / ".storyplanner-mcp-settings.json"
DESKTOP_SESSION_FILE = ROOT / ".storyplanner-session.json"
GOOGLE_OAUTH_CLIENT_FILE = ROOT / ".storyplanner-google-oauth-client.json"
GOOGLE_OAUTH_TOKEN_FILE = ROOT / ".storyplanner-google-oauth-token.json"
FRONTEND_ASSETS = BUNDLE_ROOT / "frontend" / "public" / "assets"
bundled_sample = BUNDLE_ROOT / "sample-project" / "幽町奇譚.storyproject"
if not DEFAULT_PROJECT_DIR.is_dir() and bundled_sample.is_dir():
    DEFAULT_PROJECT_DIR.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(bundled_sample, DEFAULT_PROJECT_DIR)
PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
RESTORED_PROJECTS.mkdir(parents=True, exist_ok=True)
BACKUPS_ROOT.mkdir(parents=True, exist_ok=True)
FIGMA_PUBLISH_ROOT.mkdir(parents=True, exist_ok=True)

DEFAULT_BACKUP_SETTINGS = {"enabled": True, "interval_minutes": 10, "retention_count": 20}
APP_VERSION = "0.1.8"
BACKUP_LOCK = threading.Lock()
DESKTOP_SESSION_LOCK = threading.Lock()
GOOGLE_OAUTH_LOCK = threading.Lock()
GOOGLE_OAUTH_STATES: dict[str, dict[str, Any]] = {}
BACKUP_VALIDATION_CACHE: dict[tuple[str, int, int, str], tuple[bool, str]] = {}


def enable_foreign_keys(dbapi_connection, _) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def manifest_data(path: Path) -> dict[str, Any]:
    try:
        return json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def registered_project_entries() -> list[dict[str, str]]:
    if not PROJECT_REGISTRY_FILE.is_file():
        return []
    try:
        data = json.loads(PROJECT_REGISTRY_FILE.read_text(encoding="utf-8"))
        entries = data.get("projects", [])
        return [
            {"id": str(item["id"]), "path": str(item["path"])}
            for item in entries
            if isinstance(item, dict) and item.get("id") and item.get("path")
        ]
    except Exception:
        return []


def write_project_registry(entries: list[dict[str, str]]) -> None:
    temporary = PROJECT_REGISTRY_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps({"projects": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(PROJECT_REGISTRY_FILE)


def valid_project_directory(path: Path) -> bool:
    return path.is_dir() and (path / "manifest.json").is_file() and (path / "project.db").is_file()


def project_directories() -> list[Path]:
    candidates = [DEFAULT_PROJECT_DIR]
    candidates.extend(PROJECTS_ROOT.glob("*.storyproject"))
    candidates.extend(path for path in RESTORED_PROJECTS.iterdir() if path.is_dir())
    candidates.extend(Path(item["path"]) for item in registered_project_entries())
    if ACTIVE_STATE_FILE.is_file():
        try:
            candidates.append(Path(json.loads(ACTIVE_STATE_FILE.read_text(encoding="utf-8"))["path"]))
        except Exception:
            pass
    result: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            resolved = candidate.expanduser().resolve()
        except (OSError, RuntimeError):
            continue
        key = os.path.normcase(str(resolved))
        if key not in seen and valid_project_directory(resolved):
            seen.add(key)
            result.append(resolved)
    return result


def register_project_directory(path_value: str) -> tuple[Path, dict[str, Any]]:
    if not path_value.strip():
        raise ValueError("請選擇 .storyproject 專案資料夾")
    path = Path(path_value).expanduser().resolve()
    if path.suffix.lower() != ".storyproject":
        raise ValueError("請選擇副檔名為 .storyproject 的專案資料夾")
    if not valid_project_directory(path):
        raise ValueError("資料夾缺少 manifest.json 或 project.db")
    manifest = manifest_data(path)
    project_id = str(manifest.get("project_id", "")).strip()
    if not project_id:
        raise ValueError("manifest.json 缺少 project_id")
    for existing in project_directories():
        if existing != path and manifest_data(existing).get("project_id") == project_id:
            raise ValueError(f"同一專案已從另一位置登錄：{existing}")
    entries = [item for item in registered_project_entries() if item["id"] != project_id]
    entries.append({"id": project_id, "path": str(path)})
    write_project_registry(entries)
    return path, manifest


WINDOWS_FOLDER_DIALOG_SCRIPT = """
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = $env:ARCADV_DIALOG_DESCRIPTION
$dialog.ShowNewFolderButton = $true
if (Test-Path -LiteralPath $env:ARCADV_INITIAL_PATH) { $dialog.SelectedPath = $env:ARCADV_INITIAL_PATH }
if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($env:ARCADV_DIALOG_RESULT, $dialog.SelectedPath, $utf8)
}
"""


def run_windows_folder_dialog(description: str, start_path: Path) -> str | None:
    result_handle = tempfile.NamedTemporaryFile(prefix="arcadv-folder-", suffix=".txt", delete=False)
    result_path = Path(result_handle.name)
    result_handle.close()
    environment = os.environ.copy()
    environment["ARCADV_DIALOG_DESCRIPTION"] = description
    environment["ARCADV_INITIAL_PATH"] = str(start_path.resolve())
    environment["ARCADV_DIALOG_RESULT"] = str(result_path)
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-STA", "-Command", WINDOWS_FOLDER_DIALOG_SCRIPT],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=environment,
            creationflags=creation_flags, timeout=900, check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "無法開啟資料夾選擇器")
        selected = result_path.read_text(encoding="utf-8-sig").strip()
        return selected or None
    finally:
        result_path.unlink(missing_ok=True)


def choose_project_folder(mode: str, initial_path: str = "") -> str | None:
    if os.name != "nt":
        raise RuntimeError("原生資料夾選擇器目前僅支援 Windows；仍可直接貼上完整路徑")
    description = "選擇要儲存專案的資料夾" if mode == "create" else "選擇要開啟的 .storyproject 資料夾"
    start_path = Path(initial_path).expanduser() if initial_path.strip() else (PROJECTS_ROOT if mode == "create" else ROOT)
    if not start_path.is_dir():
        start_path = start_path.parent if start_path.parent.is_dir() else ROOT
    return run_windows_folder_dialog(description, start_path)


def active_path_from_state() -> Path:
    if ACTIVE_STATE_FILE.is_file():
        try:
            saved = Path(json.loads(ACTIVE_STATE_FILE.read_text(encoding="utf-8"))["path"]).resolve()
            if saved in project_directories():
                return saved
        except Exception:
            pass
    return DEFAULT_PROJECT_DIR.resolve()


PROJECT_DIR = active_path_from_state()
DB_PATH = PROJECT_DIR / "project.db"
ASSET_ORIGINALS = PROJECT_DIR / "assets" / "originals"
ASSET_WEB = PROJECT_DIR / "assets" / "web"
ASSET_THUMBS = PROJECT_DIR / "assets" / "thumbnails"
ATTACHMENTS = PROJECT_DIR / "attachments"
EXPORTS = PROJECT_DIR / "exports"
ACTIVE_PROJECT_ID = manifest_data(PROJECT_DIR).get("project_id", SEED_PROJECT_ID)
engine = None
SessionLocal = None
ACTIVE_SCHEMA_REVISION = str(manifest_data(PROJECT_DIR).get("schema_revision", ""))
PROJECT_SAFE_MODE: dict[str, str] | None = None


class ProjectDatabaseError(RuntimeError):
    """Raised before a project database can be opened or migrated safely."""


def database_integrity_error(path: Path) -> str | None:
    database_path = path.resolve()
    if not database_path.is_file():
        return "找不到 project.db"
    connection = None
    try:
        connection = sqlite3.connect(f"file:{database_path.as_posix()}?mode=ro", uri=True, timeout=2)
        connection.execute("PRAGMA query_only=ON")
        result = connection.execute("PRAGMA quick_check").fetchone()
        if not result or result[0] != "ok":
            return str(result[0] if result else "資料庫未回傳檢查結果")
        return None
    except sqlite3.Error as exc:
        return str(exc)
    finally:
        if connection is not None:
            connection.close()


def database_integrity_ok(path: Path | None = None) -> bool:
    return database_integrity_error(path or DB_PATH) is None


def enter_project_safe_mode(path: Path, reason: str) -> None:
    global PROJECT_DIR, DB_PATH, ASSET_ORIGINALS, ASSET_WEB, ASSET_THUMBS, ATTACHMENTS, EXPORTS, ACTIVE_PROJECT_ID, ACTIVE_SCHEMA_REVISION, PROJECT_SAFE_MODE, engine, SessionLocal
    resolved = path.resolve()
    if engine is not None:
        engine.dispose()
    manifest = manifest_data(resolved)
    PROJECT_DIR = resolved
    DB_PATH = resolved / "project.db"
    ASSET_ORIGINALS = resolved / "assets" / "originals"
    ASSET_WEB = resolved / "assets" / "web"
    ASSET_THUMBS = resolved / "assets" / "thumbnails"
    ATTACHMENTS = resolved / "attachments"
    EXPORTS = resolved / "exports"
    ACTIVE_PROJECT_ID = str(manifest.get("project_id", SEED_PROJECT_ID))
    ACTIVE_SCHEMA_REVISION = str(manifest.get("schema_revision", ""))
    engine = None
    SessionLocal = None
    PROJECT_SAFE_MODE = {
        "project_id": ACTIVE_PROJECT_ID,
        "project_name": str(manifest.get("name", resolved.stem)),
        "project_path": str(resolved),
        "error": reason,
    }


def configure_project(path: Path, persist: bool = True) -> None:
    global PROJECT_DIR, DB_PATH, ASSET_ORIGINALS, ASSET_WEB, ASSET_THUMBS, ATTACHMENTS, EXPORTS, ACTIVE_PROJECT_ID, ACTIVE_SCHEMA_REVISION, PROJECT_SAFE_MODE, engine, SessionLocal
    resolved = path.resolve()
    if resolved not in project_directories():
        raise HTTPException(404, "Project folder not found")
    target_db = resolved / "project.db"
    integrity_error = database_integrity_error(target_db)
    if integrity_error:
        raise ProjectDatabaseError(f"資料庫完整性檢查未通過：{integrity_error}")
    target_engine = None
    try:
        target_revision = migrate_database(target_db)
        update_manifest_schema(resolved, target_revision)
        target_engine = create_engine(f"sqlite:///{target_db.as_posix()}", connect_args={"check_same_thread": False})
        event.listen(target_engine, "connect", enable_foreign_keys)
        target_session = sessionmaker(bind=target_engine, expire_on_commit=False)
        target_asset_originals = resolved / "assets" / "originals"
        target_asset_web = resolved / "assets" / "web"
        target_asset_thumbs = resolved / "assets" / "thumbnails"
        target_attachments = resolved / "attachments"
        target_exports = resolved / "exports"
        for folder in (target_asset_originals, target_asset_web, target_asset_thumbs, target_attachments, target_exports):
            folder.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        if target_engine is not None:
            target_engine.dispose()
        raise ProjectDatabaseError(f"資料庫無法安全開啟：{exc}") from exc
    previous_engine = engine
    PROJECT_DIR = resolved
    DB_PATH = target_db
    ASSET_ORIGINALS = target_asset_originals
    ASSET_WEB = target_asset_web
    ASSET_THUMBS = target_asset_thumbs
    ATTACHMENTS = target_attachments
    EXPORTS = target_exports
    ACTIVE_PROJECT_ID = manifest_data(PROJECT_DIR).get("project_id", SEED_PROJECT_ID)
    ACTIVE_SCHEMA_REVISION = target_revision
    engine = target_engine
    SessionLocal = target_session
    PROJECT_SAFE_MODE = None
    if previous_engine is not None and previous_engine is not target_engine:
        previous_engine.dispose()
    if persist:
        ACTIVE_STATE_FILE.write_text(json.dumps({"path": str(PROJECT_DIR)}, ensure_ascii=False), encoding="utf-8")
        session_heartbeat = globals().get("heartbeat_desktop_session")
        if callable(session_heartbeat):
            session_heartbeat()


def backfill_seed_assets(session: Session) -> None:
    definitions = {
        "asset-seed-station": ("station.png", ["node-sc001"]),
        "asset-seed-inn": ("inn.png", ["node-sc002", "node-sc011"]),
        "asset-seed-ruins": ("ruins.png", ["node-sc010", "node-sc020"]),
    }
    for asset_id, (filename, node_ids) in definitions.items():
        path = ASSET_ORIGINALS / filename
        if not path.is_file():
            continue
        thumb_path = ASSET_THUMBS / filename
        if not thumb_path.is_file() or thumb_path.stat().st_size > 600_000:
            with Image.open(path) as source:
                thumb = ImageOps.exif_transpose(source).copy()
                thumb.thumbnail((320, 320), Image.Resampling.LANCZOS)
                thumb.save(thumb_path, optimize=True)
        asset = session.get(Asset, asset_id)
        if not asset:
            with Image.open(path) as image:
                width, height = image.size
            asset = Asset(
                id=asset_id, project_id=SEED_PROJECT_ID, kind="scene", name=filename,
                relative_path=f"assets/originals/{filename}", web_path=f"assets/web/{filename}",
                thumbnail_path=f"assets/thumbnails/{filename}", mime_type="image/png",
                width=width, height=height, hash=hashlib.sha256(path.read_bytes()).hexdigest(), status="final",
            )
            session.add(asset)
        for node_id in node_ids:
            usage_id = f"usage-{asset_id}-{node_id}"
            if not session.get(AssetUsage, usage_id):
                session.add(AssetUsage(id=usage_id, asset_id=asset_id, entity_type="story_node", entity_id=node_id, usage_role="cover"))


try:
    configure_project(PROJECT_DIR, persist=False)
except Exception as startup_error:
    enter_project_safe_mode(PROJECT_DIR, str(startup_error))
if SessionLocal is not None:
    with SessionLocal() as initial_session:
        if PROJECT_DIR == DEFAULT_PROJECT_DIR.resolve():
            seed_database(initial_session)
            backfill_seed_assets(initial_session)
            initial_session.commit()

app = FastAPI(title="敘事工坊 Story Planner API", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "https://www.figma.com", "https://figma.com", "null"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS), name="seed-assets")


@app.middleware("http")
async def safe_mode_api_guard(request: Request, call_next):
    if PROJECT_SAFE_MODE and request.url.path.startswith("/api/"):
        path = request.url.path
        method = request.method.upper()
        allowed = (
            (method == "GET" and path in {"/api/health", "/api/recovery", "/api/projects"})
            or (method == "POST" and bool(re.fullmatch(r"/api/projects/[^/]+/open", path)))
            or (method == "GET" and bool(re.fullmatch(r"/api/projects/[^/]+/backups", path)))
            or (method == "GET" and bool(re.fullmatch(r"/api/projects/[^/]+/backups/[^/]+/download", path)))
            or (method == "POST" and bool(re.fullmatch(r"/api/projects/[^/]+/backups/[^/]+/restore", path)))
        )
        if not allowed:
            return JSONResponse(
                status_code=503,
                content={"detail": "專案資料庫未通過安全檢查，目前只允許復原或切換到其他專案。"},
            )
    return await call_next(request)


def active_project_identity() -> dict[str, str]:
    manifest = manifest_data(PROJECT_DIR)
    return {
        "project_id": str(manifest.get("project_id", ACTIVE_PROJECT_ID)),
        "project_name": str(manifest.get("name", PROJECT_DIR.stem)),
        "project_path": str(PROJECT_DIR),
    }


def begin_desktop_session() -> str:
    """Mark a desktop run as open and preserve evidence of an unclean prior exit."""
    with DESKTOP_SESSION_LOCK:
        previous = load_json(DESKTOP_SESSION_FILE)
        now = datetime.now().astimezone().isoformat()
        recovery = previous.get("recovery") if isinstance(previous.get("recovery"), dict) else None
        if previous.get("status") == "open" and previous.get("session_id"):
            recovery = {
                "detected_at": now,
                "previous_session_id": str(previous.get("session_id", "")),
                "previous_started_at": str(previous.get("started_at", "")),
                "previous_last_seen_at": str(previous.get("last_seen_at", previous.get("started_at", ""))),
                "project_id": str(previous.get("project_id", ACTIVE_PROJECT_ID)),
                "project_name": str(previous.get("project_name", PROJECT_DIR.stem)),
                "project_path": str(previous.get("project_path", PROJECT_DIR)),
            }
        session_id = str(uuid.uuid4())
        atomic_json_write(DESKTOP_SESSION_FILE, {
            "session_id": session_id,
            "status": "open",
            "started_at": now,
            "last_seen_at": now,
            **active_project_identity(),
            "recovery": recovery,
        })
        return session_id


def heartbeat_desktop_session() -> None:
    with DESKTOP_SESSION_LOCK:
        state = load_json(DESKTOP_SESSION_FILE)
        if state.get("status") != "open" or not state.get("session_id"):
            return
        state.update(active_project_identity())
        state["last_seen_at"] = datetime.now().astimezone().isoformat()
        atomic_json_write(DESKTOP_SESSION_FILE, state)


def finish_desktop_session(session_id: str) -> None:
    with DESKTOP_SESSION_LOCK:
        state = load_json(DESKTOP_SESSION_FILE)
        if state.get("session_id") != session_id or state.get("status") != "open":
            return
        now = datetime.now().astimezone().isoformat()
        state.update({"status": "closed", "last_seen_at": now, "closed_at": now})
        atomic_json_write(DESKTOP_SESSION_FILE, state)


def recovery_status() -> dict[str, Any]:
    with DESKTOP_SESSION_LOCK:
        state = load_json(DESKTOP_SESSION_FILE)
        notice = state.get("recovery") if isinstance(state.get("recovery"), dict) else None
    identity = active_project_identity()
    safe_mode = PROJECT_SAFE_MODE
    backups: list[dict[str, Any]] = []
    if safe_mode or (notice and notice.get("project_id") == ACTIVE_PROJECT_ID):
        backups = validated_backup_metadata(ACTIVE_PROJECT_ID)
    backup = next((item for item in backups if item.get("valid") is True), None)
    return {
        "required": safe_mode is not None or notice is not None,
        "safe_mode": safe_mode is not None,
        "project_id": str((safe_mode or notice or identity).get("project_id", ACTIVE_PROJECT_ID)),
        "project_name": str((safe_mode or notice or identity).get("project_name", PROJECT_DIR.stem)),
        "project_path": str((safe_mode or notice or identity).get("project_path", PROJECT_DIR)),
        "database_error": str((safe_mode or {}).get("error", "")),
        "detected_at": str((notice or {}).get("detected_at", "")),
        "previous_started_at": str((notice or {}).get("previous_started_at", "")),
        "previous_last_seen_at": str((notice or {}).get("previous_last_seen_at", "")),
        "database_ok": safe_mode is None and database_integrity_ok(),
        "backup": backup,
        "backups": backups,
    }


def dismiss_desktop_recovery() -> None:
    with DESKTOP_SESSION_LOCK:
        state = load_json(DESKTOP_SESSION_FILE)
        if not state:
            return
        state["recovery"] = None
        atomic_json_write(DESKTOP_SESSION_FILE, state)


NODE_FIELDS = ["id", "chapter_id", "readable_id", "node_type", "title", "summary", "purpose", "status", "position_x", "position_y", "location_id", "location", "time", "characters", "developer_notes", "cover_url", "condition_expression"]
NODE_TYPE_LABELS = {
    "scene": "普通劇情", "choice": "玩家選項", "condition": "條件判定",
    "battle": "戰鬥／關卡", "minigame": "小遊戲／互動", "cutscene": "過場演出",
    "junction": "流程匯合", "ending": "結局", "note": "設計備註", "info": "舊版資訊",
}
ALLOWED_NODE_TYPES = set(NODE_TYPE_LABELS)
NON_FLOW_NODE_TYPES = {"note", "info"}
NODE_TYPE_PREFIXES = {
    "scene": "SC", "choice": "CH", "condition": "IF", "battle": "BT", "minigame": "MG",
    "cutscene": "CS", "junction": "JN", "ending": "ED", "note": "NT", "info": "NT",
}
EDGE_TYPE_LABELS = {"normal": "一般流程", "condition": "條件分支", "choice": "選項分支", "reference": "關聯／待確認"}
NON_FLOW_EDGE_TYPES = {"reference"}
EDGE_FIELDS = ["id", "source_node_id", "target_node_id", "label", "edge_type", "condition_expression"]
SCRIPT_FIELDS = ["id", "node_id", "sort_order", "block_type", "speaker", "text", "expression", "command", "background", "sound", "notes"]
ATTACHMENT_FIELDS = ["id", "node_id", "name", "mime_type", "size", "hash", "created_at"]
CHAPTER_FIELDS = ["id", "title", "summary", "sort_order", "status"]
VARIABLE_FIELDS = ["id", "name", "data_type", "initial_value", "description"]
VARIABLE_EFFECT_FIELDS = ["id", "node_id", "variable_id", "sort_order", "operation", "value", "timing"]
CHARACTER_FIELDS = ["id", "name", "role", "description", "notes", "status"]
LOCATION_FIELDS = ["id", "name", "region", "description", "notes", "status"]
REVISION_FIELDS = ["id", "node_id", "sequence", "reason", "summary", "content_hash", "restored_from_id", "created_at"]
REVISION_RETENTION = 100
ANNOTATION_TYPES = {"arrow", "rectangle", "number", "text", "blur"}
def row_dict(row: Any, fields: list[str]) -> dict[str, Any]:
    return {field: getattr(row, field) for field in fields}


def node_character_ids(session: Session, node_id: str) -> list[str]:
    return list(session.scalars(
        select(NodeCharacter.character_id)
        .where(NodeCharacter.node_id == node_id)
        .order_by(NodeCharacter.sort_order, NodeCharacter.character_id)
    ))


def node_payload(session: Session, node: StoryNode, character_ids: list[str] | None = None) -> dict[str, Any]:
    return {**row_dict(node, NODE_FIELDS), "character_ids": character_ids if character_ids is not None else node_character_ids(session, node.id)}


def reference_payload(item: Character | Location, usage_node_ids: list[str] | None = None) -> dict[str, Any]:
    fields = CHARACTER_FIELDS if isinstance(item, Character) else LOCATION_FIELDS
    node_ids = usage_node_ids or []
    return {**row_dict(item, fields), "usage_node_ids": node_ids, "usage_count": len(node_ids)}


def node_project_id(session: Session, node: StoryNode) -> str:
    chapter = session.get(Chapter, node.chapter_id)
    if not chapter:
        raise HTTPException(400, "Node chapter is missing")
    return chapter.project_id


def replace_node_character_links(session: Session, node: StoryNode, character_ids: list[str], project_id: str) -> None:
    normalized: list[str] = []
    characters: list[Character] = []
    for raw_id in character_ids:
        character_id = str(raw_id).strip()
        if not character_id or character_id in normalized:
            continue
        character = session.get(Character, character_id)
        if not character or character.project_id != project_id:
            raise HTTPException(400, "Node references an invalid project character")
        normalized.append(character_id)
        characters.append(character)
    for link in session.scalars(select(NodeCharacter).where(NodeCharacter.node_id == node.id)):
        session.delete(link)
    session.flush()
    session.add_all([
        NodeCharacter(node_id=node.id, character_id=character.id, sort_order=index + 1)
        for index, character in enumerate(characters)
    ])
    node.characters = "、".join(character.name for character in characters)


def apply_node_resource_links(session: Session, node: StoryNode, payload: dict[str, Any]) -> None:
    project_id = node_project_id(session, node)
    if "location_id" in payload:
        location_id = str(payload.get("location_id") or "").strip()
        if location_id:
            location = session.get(Location, location_id)
            if not location or location.project_id != project_id:
                raise HTTPException(400, "Node references an invalid project location")
            node.location_id = location.id
            node.location = location.name
        else:
            node.location_id = None
            node.location = ""
    elif "location" in payload:
        node.location = str(payload.get("location") or "").strip()
        location = session.scalar(select(Location).where(Location.project_id == project_id, Location.name == node.location)) if node.location else None
        node.location_id = location.id if location else None

    if "character_ids" in payload:
        raw_ids = payload.get("character_ids")
        if not isinstance(raw_ids, list):
            raise HTTPException(400, "character_ids must be a list")
        replace_node_character_links(session, node, raw_ids, project_id)
    elif "characters" in payload:
        node.characters = str(payload.get("characters") or "").strip()
        names = parse_character_names(node.characters)
        character_by_name = {
            item.name: item.id
            for item in session.scalars(select(Character).where(Character.project_id == project_id, Character.name.in_(names)))
        } if names else {}
        replace_node_character_links(session, node, [character_by_name[name] for name in names if name in character_by_name], project_id)
        if any(name not in character_by_name for name in names):
            node.characters = "、".join(names)


def node_snapshot(session: Session, node_id: str) -> dict[str, Any]:
    node = session.get(StoryNode, node_id)
    if not node:
        raise HTTPException(404, "Node not found")
    document = session.get(NodeDocument, node_id)
    blocks = session.scalars(select(ScriptBlock).where(ScriptBlock.node_id == node_id).order_by(ScriptBlock.sort_order)).all()
    effects = session.scalars(select(VariableEffect).where(VariableEffect.node_id == node_id).order_by(VariableEffect.sort_order)).all()
    return {
        "node": node_payload(session, node),
        "document": {
            "node_id": node_id,
            "tiptap_json": json.loads(document.tiptap_json) if document else {"type": "doc", "content": []},
            "plain_text": document.plain_text if document else "",
        },
        "scripts": [row_dict(block, SCRIPT_FIELDS) for block in blocks],
        "variable_effects": [row_dict(effect, VARIABLE_EFFECT_FIELDS) for effect in effects],
    }


def revision_payload(revision: NodeRevision) -> dict[str, Any]:
    result = row_dict(revision, REVISION_FIELDS)
    snapshot = json.loads(revision.snapshot_json)
    result["word_count"] = len(re.sub(r"\s", "", snapshot["document"]["plain_text"]))
    result["script_count"] = len(snapshot["scripts"])
    result["effect_count"] = len(snapshot["variable_effects"])
    return result


def project_revision_payload(revision: NodeRevision, node: StoryNode, chapter: Chapter) -> dict[str, Any]:
    return {
        **revision_payload(revision),
        "node_readable_id": node.readable_id,
        "node_title": node.title,
        "node_type": node.node_type,
        "chapter_id": chapter.id,
        "chapter_title": chapter.title,
    }


def record_node_revision(
    session: Session,
    node_id: str,
    summary: str,
    reason: str = "automatic",
    *,
    force: bool = False,
    restored_from_id: str = "",
) -> NodeRevision:
    session.flush()
    snapshot = node_snapshot(session, node_id)
    serialized = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    latest = session.scalar(
        select(NodeRevision).where(NodeRevision.node_id == node_id).order_by(NodeRevision.sequence.desc()).limit(1)
    )
    if latest and latest.content_hash == digest and not force:
        return latest
    revision = NodeRevision(
        id=f"revision-{uuid.uuid4()}",
        node_id=node_id,
        sequence=(latest.sequence + 1) if latest else 1,
        reason=reason,
        summary=summary,
        snapshot_json=serialized,
        content_hash=digest,
        restored_from_id=restored_from_id,
        created_at=now_iso(),
    )
    session.add(revision)
    session.flush()
    stale = session.scalars(
        select(NodeRevision).where(NodeRevision.node_id == node_id).order_by(NodeRevision.sequence.desc()).offset(REVISION_RETENTION)
    ).all()
    for item in stale:
        session.delete(item)
    return revision


def apply_node_snapshot(session: Session, node_id: str, snapshot: dict[str, Any]) -> None:
    node = session.get(StoryNode, node_id)
    if not node:
        raise HTTPException(404, "Node not found")
    node_values = snapshot.get("node", {})
    target_chapter = str(node_values.get("chapter_id", node.chapter_id))
    if not session.get(Chapter, target_chapter):
        raise HTTPException(409, "Revision references a chapter that no longer exists")
    for field in NODE_FIELDS:
        if field not in {"id", "location_id", "location", "characters"} and field in node_values:
            setattr(node, field, node_values[field])
    apply_node_resource_links(session, node, node_values)

    document_values = snapshot.get("document", {})
    document = session.get(NodeDocument, node_id)
    if not document:
        document = NodeDocument(node_id=node_id)
        session.add(document)
    document.tiptap_json = json.dumps(document_values.get("tiptap_json", {"type": "doc", "content": []}), ensure_ascii=False)
    document.plain_text = str(document_values.get("plain_text", ""))
    document.updated_at = now_iso()

    for block in session.scalars(select(ScriptBlock).where(ScriptBlock.node_id == node_id)):
        session.delete(block)
    for effect in session.scalars(select(VariableEffect).where(VariableEffect.node_id == node_id)):
        session.delete(effect)
    session.flush()

    for index, values in enumerate(snapshot.get("scripts", [])):
        session.add(ScriptBlock(
            **{field: (node_id if field == "node_id" else values.get(field, "")) for field in SCRIPT_FIELDS if field != "sort_order"},
            sort_order=index + 1,
        ))
    for index, values in enumerate(snapshot.get("variable_effects", [])):
        variable_id = str(values.get("variable_id", ""))
        if not session.get(Variable, variable_id):
            raise HTTPException(409, "Revision references a variable that no longer exists")
        session.add(VariableEffect(
            id=str(values.get("id") or f"effect-{uuid.uuid4()}"), node_id=node_id, variable_id=variable_id,
            sort_order=index + 1, operation=str(values.get("operation", "set")),
            value=str(values.get("value", "")), timing=str(values.get("timing", "exit")),
        ))


def graph_data(session: Session, project_id: str | None = None) -> dict[str, Any]:
    project_id = project_id or ACTIVE_PROJECT_ID
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    chapters = list(session.scalars(select(Chapter).where(Chapter.project_id == project_id).order_by(Chapter.sort_order)))
    chapter_ids = [chapter.id for chapter in chapters]
    nodes = list(session.scalars(select(StoryNode).where(StoryNode.chapter_id.in_(chapter_ids)))) if chapter_ids else []
    node_ids = [node.id for node in nodes]
    edges = list(session.scalars(select(StoryEdge).where(StoryEdge.source_node_id.in_(node_ids)))) if node_ids else []
    variables = list(session.scalars(select(Variable).where(Variable.project_id == project_id)))
    variable_effects = list(session.scalars(select(VariableEffect).where(VariableEffect.node_id.in_(node_ids)).order_by(VariableEffect.node_id, VariableEffect.sort_order))) if node_ids else []
    characters = list(session.scalars(select(Character).where(Character.project_id == project_id).order_by(Character.name)))
    locations = list(session.scalars(select(Location).where(Location.project_id == project_id).order_by(Location.name)))
    character_links = session.execute(
        select(NodeCharacter.node_id, NodeCharacter.character_id)
        .where(NodeCharacter.node_id.in_(node_ids))
        .order_by(NodeCharacter.node_id, NodeCharacter.sort_order, NodeCharacter.character_id)
    ).all() if node_ids else []
    node_character_map: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    character_usage_map: dict[str, list[str]] = {character.id: [] for character in characters}
    for node_id, character_id in character_links:
        node_character_map.setdefault(node_id, []).append(character_id)
        character_usage_map.setdefault(character_id, []).append(node_id)
    location_usage_map: dict[str, list[str]] = {location.id: [] for location in locations}
    for node in nodes:
        if node.location_id:
            location_usage_map.setdefault(node.location_id, []).append(node.id)
    return {
        "project": {"id": project.id, "name": project.name, "description": project.description, "language": project.language, "updated_at": project.updated_at},
        "chapters": [row_dict(item, CHAPTER_FIELDS) for item in chapters],
        "nodes": [node_payload(session, item, node_character_map.get(item.id, [])) for item in nodes],
        "edges": [row_dict(item, EDGE_FIELDS) for item in edges],
        "variables": [row_dict(item, VARIABLE_FIELDS) for item in variables],
        "variable_effects": [row_dict(item, VARIABLE_EFFECT_FIELDS) for item in variable_effects],
        "characters": [reference_payload(item, character_usage_map.get(item.id, [])) for item in characters],
        "locations": [reference_payload(item, location_usage_map.get(item.id, [])) for item in locations],
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": APP_VERSION,
        "project": ACTIVE_PROJECT_ID,
        "schema_revision": ACTIVE_SCHEMA_REVISION,
        "safe_mode": PROJECT_SAFE_MODE is not None,
    }


@app.get("/api/recovery")
def get_recovery_status() -> dict[str, Any]:
    return recovery_status()


@app.post("/api/recovery/heartbeat")
def post_recovery_heartbeat() -> dict[str, bool]:
    heartbeat_desktop_session()
    return {"ok": True}


@app.post("/api/recovery/dismiss")
def post_recovery_dismiss() -> dict[str, bool]:
    dismiss_desktop_recovery()
    return {"ok": True}


@app.get("/project-assets/{asset_path:path}")
def project_asset(asset_path: str) -> FileResponse:
    path = (ASSET_WEB / asset_path).resolve()
    if ASSET_WEB.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Asset not found")
    return FileResponse(path)


@app.get("/project-thumbnails/{asset_path:path}")
def project_thumbnail(asset_path: str) -> FileResponse:
    path = (ASSET_THUMBS / asset_path).resolve()
    if ASSET_THUMBS.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Thumbnail not found")
    return FileResponse(path)


@app.get("/api/project-templates")
def project_templates() -> list[dict[str, Any]]:
    return list_project_templates()


@app.post("/api/projects/{project_id}/templates")
def post_project_template(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    description = str(payload.get("description", "")).strip()
    with SessionLocal() as session:
        graph = graph_data(session, project_id)
    try:
        return save_custom_template(graph, name, description)
    except ValueError as exc:
        status = 409 if "already exists" in str(exc) else 400
        raise HTTPException(status, str(exc)) from exc


@app.delete("/api/project-templates/{template_id}")
def delete_project_template(template_id: str) -> dict[str, bool]:
    if not template_id.startswith("custom-"):
        raise HTTPException(400, "Built-in templates cannot be deleted")
    if not delete_custom_template(template_id):
        raise HTTPException(404, "Template not found")
    return {"ok": True}


@app.get("/api/projects")
def list_projects() -> list[dict[str, Any]]:
    result = []
    for path in project_directories():
        manifest = manifest_data(path)
        result.append({
            "id": manifest.get("project_id"),
            "name": manifest.get("name", path.stem),
            "template": manifest.get("template", "sample"),
            "path": str(path),
            "active": manifest.get("project_id") == ACTIVE_PROJECT_ID,
            "last_opened_at": manifest.get("last_opened_at", ""),
        })
    return sorted(result, key=lambda item: (not item["active"], item["name"]))


@app.post("/api/project-locations/browse")
def browse_project_location(payload: dict[str, Any]) -> dict[str, str | None]:
    mode = str(payload.get("mode", "open"))
    if mode not in {"create", "open"}:
        raise HTTPException(400, "Unknown folder selection mode")
    try:
        selected_path = choose_project_folder(mode, str(payload.get("initial_path", "")))
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"selected_path": selected_path}


@app.post("/api/projects/register")
def register_project(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        path, manifest = register_project_directory(str(payload.get("path", "")))
        configure_project(path)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(422, f"專案無法開啟：{exc}") from exc
    return {
        "id": manifest["project_id"],
        "name": manifest.get("name", path.stem),
        "template": manifest.get("template", "custom"),
        "path": str(path),
        "active": True,
        "last_opened_at": manifest.get("last_opened_at", ""),
    }


@app.post("/api/projects")
def post_project(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name", "")).strip()
    template = str(payload.get("template", "blank"))
    parent_value = str(payload.get("parent_path", "")).strip()
    if not name or len(name) > 80:
        raise HTTPException(400, "Project name must be 1-80 characters")
    parent = Path(parent_value).expanduser().resolve() if parent_value else PROJECTS_ROOT.resolve()
    if not parent.is_dir():
        raise HTTPException(400, "指定的儲存位置不存在或不是資料夾")
    try:
        path, project_id = create_project(parent, name, template)
        if parent != PROJECTS_ROOT.resolve():
            register_project_directory(str(path))
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc
    configure_project(path)
    return {"id": project_id, "name": name, "template": template, "path": str(path), "active": True}


@app.post("/api/projects/{project_id}/open")
def open_project(project_id: str) -> dict[str, Any]:
    for path in project_directories():
        manifest = manifest_data(path)
        if manifest.get("project_id") == project_id:
            manifest["last_opened_at"] = datetime.now().astimezone().isoformat()
            (path / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            try:
                configure_project(path)
            except (OSError, RuntimeError) as exc:
                raise HTTPException(422, f"專案無法安全開啟：{exc}") from exc
            return {"id": project_id, "name": manifest.get("name", path.stem), "active": True}
    raise HTTPException(404, "Project not found")


@app.get("/api/projects/{project_id}/graph")
def get_graph(project_id: str) -> dict[str, Any]:
    with SessionLocal() as session:
        return graph_data(session, project_id)


def require_project(session: Session, project_id: str) -> None:
    if not session.get(Project, project_id):
        raise HTTPException(404, "Project not found")


def search_excerpt(value: str, query: str, limit: int = 96) -> str:
    compact = re.sub(r"\s+", " ", value or "").strip()
    if not compact:
        return ""
    index = compact.casefold().find(query.casefold())
    if index < 0:
        return compact[:limit] + ("…" if len(compact) > limit else "")
    start = max(0, index - 28)
    end = min(len(compact), index + len(query) + 58)
    return ("…" if start else "") + compact[start:end] + ("…" if end < len(compact) else "")


@app.get("/api/projects/{project_id}/search")
def search_project(project_id: str, q: str = "", limit: int = 60) -> dict[str, Any]:
    query = q.strip()
    if not query:
        return {"query": "", "results": []}
    capped_limit = max(1, min(limit, 100))
    needle = query.casefold()
    with SessionLocal() as session:
        require_project(session, project_id)
        chapters = list(session.scalars(select(Chapter).where(Chapter.project_id == project_id)))
        chapter_ids = [item.id for item in chapters]
        nodes = list(session.scalars(select(StoryNode).where(StoryNode.chapter_id.in_(chapter_ids)))) if chapter_ids else []
        node_ids = [item.id for item in nodes]
        documents = {item.node_id: item for item in session.scalars(select(NodeDocument).where(NodeDocument.node_id.in_(node_ids)))} if node_ids else {}
        scripts_by_node: dict[str, list[ScriptBlock]] = {}
        if node_ids:
            for block in session.scalars(select(ScriptBlock).where(ScriptBlock.node_id.in_(node_ids)).order_by(ScriptBlock.sort_order)):
                scripts_by_node.setdefault(block.node_id, []).append(block)
        results: list[dict[str, Any]] = []

        for node in nodes:
            metadata = " ".join(str(getattr(node, field) or "") for field in ("readable_id", "title", "summary", "purpose", "location", "time", "characters", "developer_notes", "condition_expression"))
            document_text = documents.get(node.id).plain_text if node.id in documents else ""
            script_text = " ".join(" ".join(str(getattr(block, field) or "") for field in ("speaker", "text", "expression", "command", "background", "sound", "notes")) for block in scripts_by_node.get(node.id, []))
            matched_kind = "node" if needle in metadata.casefold() else "document" if needle in document_text.casefold() else "script" if needle in script_text.casefold() else ""
            if matched_kind:
                source = metadata if matched_kind == "node" else document_text if matched_kind == "document" else script_text
                results.append({
                    "id": f"{matched_kind}:{node.id}", "kind": matched_kind, "node_id": node.id,
                    "title": f"{node.readable_id}　{node.title}",
                    "subtitle": {"node": "節點資料", "document": "劇情正文", "script": "開發腳本"}[matched_kind],
                    "excerpt": search_excerpt(source, query),
                })

        reference_sets = [
            ("character", session.scalars(select(Character).where(Character.project_id == project_id)), ("name", "role", "description", "notes")),
            ("location", session.scalars(select(Location).where(Location.project_id == project_id)), ("name", "region", "description", "notes")),
            ("variable", session.scalars(select(Variable).where(Variable.project_id == project_id)), ("name", "data_type", "initial_value", "description")),
        ]
        kind_labels = {"character": "角色", "location": "地點", "variable": "變數"}
        for kind, rows, fields in reference_sets:
            for item in rows:
                value = " ".join(str(getattr(item, field) or "") for field in fields)
                if needle in value.casefold():
                    results.append({"id": item.id, "kind": kind, "title": item.name, "subtitle": kind_labels[kind], "excerpt": search_excerpt(value, query)})

        usages_by_asset: dict[str, list[AssetUsage]] = {}
        for usage in session.scalars(select(AssetUsage)):
            usages_by_asset.setdefault(usage.asset_id, []).append(usage)
        for asset in session.scalars(select(Asset).where(Asset.project_id == project_id).order_by(Asset.name)):
            usages = usages_by_asset.get(asset.id, [])
            value = " ".join([asset.name, asset.kind, asset.status, *(usage.caption for usage in usages)])
            if needle in value.casefold():
                node_id = next((usage.entity_id for usage in usages if usage.entity_id in node_ids), None)
                results.append({
                    "id": asset.id, "kind": "asset", "node_id": node_id, "title": asset.name,
                    "subtitle": f"素材 · {asset.width}×{asset.height}", "excerpt": search_excerpt(value, query),
                    "thumbnail_url": f"/project-thumbnails/{Path(asset.thumbnail_path).name}",
                })

        for attachment in session.scalars(select(Attachment).where(Attachment.node_id.in_(node_ids))) if node_ids else []:
            if needle in attachment.name.casefold():
                results.append({"id": attachment.id, "kind": "attachment", "node_id": attachment.node_id, "title": attachment.name, "subtitle": "附件", "excerpt": attachment.mime_type})

        priority = {"node": 0, "document": 1, "script": 2, "character": 3, "location": 4, "variable": 5, "asset": 6, "attachment": 7}
        results.sort(key=lambda item: (priority.get(item["kind"], 99), item["title"].casefold()))
        return {"query": query, "results": results[:capped_limit]}


def unique_name(session: Session, model: type, project_id: str, name: str, entity_id: str = "") -> None:
    existing = session.scalar(select(model).where(model.project_id == project_id, model.name == name, model.id != entity_id))
    if existing:
        raise HTTPException(409, "Name already exists")


@app.post("/api/projects/{project_id}/chapters")
def post_chapter(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        require_project(session, project_id)
        title = str(payload.get("title", "")).strip()
        if not title:
            raise HTTPException(400, "Chapter title is required")
        last_order = max(session.scalars(select(Chapter.sort_order).where(Chapter.project_id == project_id)).all(), default=-1)
        chapter = Chapter(id=str(payload.get("id") or f"chapter-{uuid.uuid4()}"), project_id=project_id, title=title,
                          summary=str(payload.get("summary", "")), sort_order=int(payload.get("sort_order", last_order + 1)),
                          status=str(payload.get("status", "draft")))
        session.add(chapter)
    return row_dict(chapter, CHAPTER_FIELDS)


@app.patch("/api/chapters/{chapter_id}")
def patch_chapter(chapter_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        chapter = session.get(Chapter, chapter_id)
        if not chapter:
            raise HTTPException(404, "Chapter not found")
        for field in ("title", "summary", "sort_order", "status"):
            if field in payload:
                setattr(chapter, field, payload[field])
        if not chapter.title.strip():
            raise HTTPException(400, "Chapter title is required")
    return row_dict(chapter, CHAPTER_FIELDS)


@app.delete("/api/chapters/{chapter_id}")
def delete_chapter(chapter_id: str) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        chapter = session.get(Chapter, chapter_id)
        if not chapter:
            raise HTTPException(404, "Chapter not found")
        if session.scalar(select(StoryNode.id).where(StoryNode.chapter_id == chapter_id).limit(1)):
            raise HTTPException(409, "Chapter still contains nodes")
        session.delete(chapter)
    return {"ok": True}


@app.post("/api/projects/{project_id}/variables")
def post_variable(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        require_project(session, project_id)
        name = str(payload.get("name", "")).strip()
        if not name:
            raise HTTPException(400, "Variable name is required")
        unique_name(session, Variable, project_id, name)
        data_type = str(payload.get("data_type", "boolean"))
        initial_value = str(payload.get("initial_value", {"boolean": "false", "integer": "0", "string": ""}.get(data_type, "")))
        validate_variable_value(data_type, initial_value, "initial value")
        item = Variable(id=str(payload.get("id") or f"var-{uuid.uuid4()}"), project_id=project_id, name=name,
                        data_type=data_type, initial_value=initial_value,
                        description=str(payload.get("description", "")))
        session.add(item)
    return row_dict(item, VARIABLE_FIELDS)


@app.patch("/api/variables/{item_id}")
def patch_variable(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        item = session.get(Variable, item_id)
        if not item:
            raise HTTPException(404, "Variable not found")
        if "name" in payload:
            name = str(payload["name"]).strip()
            if not name:
                raise HTTPException(400, "Variable name is required")
            unique_name(session, Variable, item.project_id, name, item.id)
            item.name = name
        data_type = str(payload.get("data_type", item.data_type))
        initial_value = str(payload.get("initial_value", item.initial_value))
        validate_variable_value(data_type, initial_value, "initial value")
        for effect in session.scalars(select(VariableEffect).where(VariableEffect.variable_id == item.id)):
            validate_effect_values(data_type, effect.operation, effect.value)
        item.data_type = data_type
        item.initial_value = initial_value
        if "description" in payload:
            item.description = str(payload["description"])
    return row_dict(item, VARIABLE_FIELDS)


@app.delete("/api/variables/{item_id}")
def delete_variable(item_id: str) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        item = session.get(Variable, item_id)
        if not item:
            raise HTTPException(404, "Variable not found")
        if session.scalar(select(VariableEffect.id).where(VariableEffect.variable_id == item_id).limit(1)):
            raise HTTPException(409, "Variable is used by one or more node effects")
        session.delete(item)
    return {"ok": True}


VARIABLE_OPERATIONS = {
    "boolean": {"set", "toggle"},
    "integer": {"set", "add", "subtract"},
    "string": {"set"},
}


def validate_variable_value(data_type: str, value: str, label: str) -> None:
    if data_type not in VARIABLE_OPERATIONS:
        raise HTTPException(400, f"Unsupported variable type: {data_type}")
    if data_type == "boolean" and value.lower() not in {"true", "false"}:
        raise HTTPException(400, f"Boolean {label} must be true or false")
    if data_type == "integer":
        try:
            int(value)
        except ValueError as exc:
            raise HTTPException(400, f"Integer {label} must be a whole number") from exc


def validate_effect_values(data_type: str, operation: str, value: str) -> None:
    if operation not in VARIABLE_OPERATIONS.get(data_type, set()):
        raise HTTPException(400, f"Operation {operation} is not valid for {data_type} variables")
    if operation != "toggle":
        validate_variable_value(data_type, value, "effect value")


@app.get("/api/nodes/{node_id}/variable-effects")
def get_variable_effects(node_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as session:
        if not session.get(StoryNode, node_id):
            raise HTTPException(404, "Node not found")
        effects = session.scalars(select(VariableEffect).where(VariableEffect.node_id == node_id).order_by(VariableEffect.sort_order))
        return [row_dict(effect, VARIABLE_EFFECT_FIELDS) for effect in effects]


@app.put("/api/nodes/{node_id}/variable-effects")
def put_variable_effects(node_id: str, payload: list[dict[str, Any]]) -> list[dict[str, Any]]:
    with SessionLocal.begin() as session:
        node = session.get(StoryNode, node_id)
        if not node:
            raise HTTPException(404, "Node not found")
        chapter = session.get(Chapter, node.chapter_id)
        if not chapter:
            raise HTTPException(400, "Node chapter is missing")
        prepared: list[VariableEffect] = []
        effect_ids: set[str] = set()
        for index, item in enumerate(payload):
            variable = session.get(Variable, str(item.get("variable_id", "")))
            if not variable or variable.project_id != chapter.project_id:
                raise HTTPException(400, "Variable effect references an invalid project variable")
            timing = str(item.get("timing", "exit"))
            if timing not in {"enter", "exit"}:
                raise HTTPException(400, "Variable effect timing must be enter or exit")
            operation = str(item.get("operation", "set"))
            value = "" if operation == "toggle" else str(item.get("value", ""))
            validate_effect_values(variable.data_type, operation, value)
            effect_id = str(item.get("id") or f"effect-{uuid.uuid4()}")
            if effect_id in effect_ids:
                raise HTTPException(400, "Variable effect IDs must be unique")
            effect_ids.add(effect_id)
            prepared.append(VariableEffect(
                id=effect_id, node_id=node_id, variable_id=variable.id, sort_order=index + 1,
                operation=operation, value=value, timing=timing,
            ))
        for effect in session.scalars(select(VariableEffect).where(VariableEffect.node_id == node_id)):
            session.delete(effect)
        session.flush()
        session.add_all(prepared)
        record_node_revision(session, node_id, "流程與變數已更新")
    return [row_dict(effect, VARIABLE_EFFECT_FIELDS) for effect in prepared]


def create_reference(project_id: str, payload: dict[str, Any], model: type, fields: list[str], prefix: str) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        require_project(session, project_id)
        name = str(payload.get("name", "")).strip()
        if not name:
            raise HTTPException(400, "Name is required")
        unique_name(session, model, project_id, name)
        values = {field: str(payload.get(field, "")) for field in fields if field not in ("id", "name")}
        values["status"] = values.get("status") or "draft"
        item = model(id=str(payload.get("id") or f"{prefix}-{uuid.uuid4()}"), project_id=project_id, name=name, **values)
        session.add(item)
        session.flush()
        result = reference_payload(item) if model in {Character, Location} else row_dict(item, fields)
    return result


def update_reference(item_id: str, payload: dict[str, Any], model: type, fields: list[str]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        item = session.get(model, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        previous_name = item.name
        if "name" in payload:
            name = str(payload["name"]).strip()
            if not name:
                raise HTTPException(400, "Name is required")
            unique_name(session, model, item.project_id, name, item.id)
            item.name = name
        for field in fields:
            if field not in ("id", "name") and field in payload:
                setattr(item, field, str(payload[field]))
        usage_node_ids: list[str] = []
        if model is Character:
            usage_node_ids = list(session.scalars(
                select(NodeCharacter.node_id)
                .where(NodeCharacter.character_id == item.id)
                .order_by(NodeCharacter.node_id)
            ))
            if item.name != previous_name and usage_node_ids:
                for node in session.scalars(select(StoryNode).where(StoryNode.id.in_(usage_node_ids))):
                    names = parse_character_names(node.characters)
                    node.characters = "、".join(item.name if name == previous_name else name for name in names)
        elif model is Location:
            linked_nodes = list(session.scalars(select(StoryNode).where(StoryNode.location_id == item.id).order_by(StoryNode.id)))
            usage_node_ids = [node.id for node in linked_nodes]
            if item.name != previous_name:
                for node in linked_nodes:
                    node.location = item.name
        result = reference_payload(item, usage_node_ids) if model in {Character, Location} else row_dict(item, fields)
    return result


def remove_reference(item_id: str, model: type) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        item = session.get(model, item_id)
        if not item:
            raise HTTPException(404, "Item not found")
        if model is Character and session.scalar(select(NodeCharacter.node_id).where(NodeCharacter.character_id == item_id).limit(1)):
            raise HTTPException(409, "Character is still linked to story nodes")
        if model is Location and session.scalar(select(StoryNode.id).where(StoryNode.location_id == item_id).limit(1)):
            raise HTTPException(409, "Location is still linked to story nodes")
        session.delete(item)
    return {"ok": True}


@app.post("/api/projects/{project_id}/characters")
def post_character(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return create_reference(project_id, payload, Character, CHARACTER_FIELDS, "character")


@app.patch("/api/characters/{item_id}")
def patch_character(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return update_reference(item_id, payload, Character, CHARACTER_FIELDS)


@app.delete("/api/characters/{item_id}")
def delete_character(item_id: str) -> dict[str, bool]:
    return remove_reference(item_id, Character)


@app.post("/api/projects/{project_id}/locations")
def post_location(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return create_reference(project_id, payload, Location, LOCATION_FIELDS, "location")


@app.patch("/api/locations/{item_id}")
def patch_location(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return update_reference(item_id, payload, Location, LOCATION_FIELDS)


@app.delete("/api/locations/{item_id}")
def delete_location(item_id: str) -> dict[str, bool]:
    return remove_reference(item_id, Location)


@app.post("/api/projects/{project_id}/nodes")
def post_node(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        chapter = session.get(Chapter, payload.get("chapter_id"))
        if not chapter or chapter.project_id != project_id:
            raise HTTPException(400, "Invalid chapter")
        if payload.get("node_type", "scene") not in ALLOWED_NODE_TYPES:
            raise HTTPException(400, "Invalid node type")
        values = {field: payload.get(field) for field in NODE_FIELDS if field in payload and field not in {"location_id", "location", "characters"}}
        node = StoryNode(**values)
        session.add(node)
        session.flush()
        apply_node_resource_links(session, node, payload)
        record_node_revision(session, node.id, "節點已建立")
        result = node_payload(session, node)
    return result


@app.post("/api/nodes/{node_id}/duplicate")
def duplicate_node(node_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        source = session.get(StoryNode, node_id)
        if not source:
            raise HTTPException(404, "Node not found")

        values = {field: getattr(source, field) for field in NODE_FIELDS if field != "id"}
        values.update({
            "id": str(payload.get("id") or f"node-{uuid.uuid4()}"),
            "readable_id": str(payload.get("readable_id") or f"{source.readable_id}_COPY"),
            "title": str(payload.get("title") or f"{source.title} 副本"),
            "position_x": int(payload.get("position_x", source.position_x + 36)),
            "position_y": int(payload.get("position_y", source.position_y + 36)),
        })
        duplicate = StoryNode(**values)
        session.add(duplicate)
        session.flush()

        source_character_ids = node_character_ids(session, source.id)
        replace_node_character_links(session, duplicate, source_character_ids, node_project_id(session, duplicate))

        document = session.get(NodeDocument, node_id)
        if document:
            session.add(NodeDocument(
                node_id=duplicate.id,
                tiptap_json=document.tiptap_json,
                plain_text=document.plain_text,
                updated_at=now_iso(),
            ))

        blocks = session.scalars(select(ScriptBlock).where(ScriptBlock.node_id == node_id).order_by(ScriptBlock.sort_order)).all()
        for block in blocks:
            block_values = {field: getattr(block, field) for field in SCRIPT_FIELDS if field not in ("id", "node_id")}
            session.add(ScriptBlock(id=f"script-{uuid.uuid4()}", node_id=duplicate.id, **block_values))

        effects = session.scalars(select(VariableEffect).where(VariableEffect.node_id == node_id).order_by(VariableEffect.sort_order)).all()
        for effect in effects:
            effect_values = {field: getattr(effect, field) for field in VARIABLE_EFFECT_FIELDS if field not in ("id", "node_id")}
            session.add(VariableEffect(id=f"effect-{uuid.uuid4()}", node_id=duplicate.id, **effect_values))

        usages = session.scalars(select(AssetUsage).where(AssetUsage.entity_id == node_id)).all()
        for usage in usages:
            session.add(AssetUsage(
                id=f"usage-{uuid.uuid4()}",
                asset_id=usage.asset_id,
                entity_type=usage.entity_type,
                entity_id=duplicate.id,
                usage_role=usage.usage_role,
                caption=usage.caption,
            ))

        record_node_revision(session, duplicate.id, "由其他節點建立副本")
        result = node_payload(session, duplicate)

    return result


@app.patch("/api/nodes/{node_id}")
def patch_node(node_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        node = session.get(StoryNode, node_id)
        if not node:
            raise HTTPException(404, "Node not found")
        if "node_type" in payload and payload["node_type"] not in ALLOWED_NODE_TYPES:
            raise HTTPException(400, "Invalid node type")
        before = {field: getattr(node, field) for field in NODE_FIELDS if field != "id"}
        before_character_ids = node_character_ids(session, node_id)
        for field in NODE_FIELDS:
            if field not in {"id", "location_id", "location", "characters"} and field in payload:
                setattr(node, field, payload[field] if payload[field] is not None else "")
        apply_node_resource_links(session, node, payload)
        changed_fields = {field for field, value in before.items() if getattr(node, field) != value}
        if node_character_ids(session, node_id) != before_character_ids:
            changed_fields.add("character_ids")
        if changed_fields and not changed_fields.issubset({"position_x", "position_y"}):
            record_node_revision(session, node_id, "節點屬性已更新")
        project = session.scalar(select(Project).join(Chapter, Project.id == Chapter.project_id).where(Chapter.id == node.chapter_id))
        if project:
            project.updated_at = now_iso()
        result = node_payload(session, node)
    return result


@app.delete("/api/nodes/{node_id}")
def delete_node(node_id: str) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        remove_node_rows(session, node_id)
    return {"ok": True}


def remove_node_rows(session: Session, node_id: str) -> None:
    """Delete a node with its edges, content, flags, links, asset usages and attachments."""
    node = session.get(StoryNode, node_id)
    if not node:
        raise HTTPException(404, "Node not found")
    for model in (StoryEdge,):
        for edge in session.scalars(select(model).where((model.source_node_id == node_id) | (model.target_node_id == node_id))):
            session.delete(edge)
    for block in session.scalars(select(ScriptBlock).where(ScriptBlock.node_id == node_id)):
        session.delete(block)
    for effect in session.scalars(select(VariableEffect).where(VariableEffect.node_id == node_id)):
        session.delete(effect)
    for link in session.scalars(select(NodeCharacter).where(NodeCharacter.node_id == node_id)):
        session.delete(link)
    document = session.get(NodeDocument, node_id)
    if document:
        session.delete(document)
    for usage in session.scalars(select(AssetUsage).where(AssetUsage.entity_type == "story_node", AssetUsage.entity_id == node_id)):
        session.delete(usage)
    for attachment in session.scalars(select(Attachment).where(Attachment.node_id == node_id)):
        path = PROJECT_DIR / attachment.relative_path
        if path.is_file():
            path.unlink()
        session.delete(attachment)
    session.delete(node)


@app.post("/api/projects/{project_id}/edges")
def post_edge(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("source_node_id") == payload.get("target_node_id"):
        raise HTTPException(400, "Self connections are not allowed")
    with SessionLocal.begin() as session:
        if not session.get(StoryNode, payload.get("source_node_id")) or not session.get(StoryNode, payload.get("target_node_id")):
            raise HTTPException(400, "Invalid node")
        values = {field: payload.get(field, "") for field in EDGE_FIELDS}
        values["edge_type"] = values["edge_type"] or "normal"
        if values["edge_type"] not in EDGE_TYPE_LABELS:
            raise HTTPException(400, "Invalid edge type")
        edge = StoryEdge(**values)
        session.add(edge)
    return row_dict(edge, EDGE_FIELDS)


@app.patch("/api/edges/{edge_id}")
def patch_edge(edge_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        edge = session.get(StoryEdge, edge_id)
        if not edge:
            raise HTTPException(404, "Edge not found")
        requested_type = str(payload.get("edge_type") or "")
        if "edge_type" in payload and requested_type != edge.edge_type and (requested_type or "normal") not in EDGE_TYPE_LABELS:
            raise HTTPException(400, "Invalid edge type")
        for field in ("label", "edge_type", "condition_expression"):
            if field in payload:
                setattr(edge, field, str(payload[field] or ""))
    return row_dict(edge, EDGE_FIELDS)


@app.delete("/api/edges/{edge_id}")
def delete_edge(edge_id: str) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        edge = session.get(StoryEdge, edge_id)
        if not edge:
            raise HTTPException(404, "Edge not found")
        session.delete(edge)
    return {"ok": True}


@app.put("/api/projects/{project_id}/node-positions")
def put_node_positions(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Save many canvas positions at once (used by automatic layout) in one transaction."""
    raw_positions = payload.get("positions")
    if not isinstance(raw_positions, list):
        raise HTTPException(400, "positions must be a list")
    positions: dict[str, tuple[int, int]] = {}
    for item in raw_positions:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise HTTPException(400, "Each position needs a node id")
        try:
            positions[item["id"]] = (round(float(item["position_x"])), round(float(item["position_y"])))
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(400, "Each position needs numeric coordinates") from exc
    with SessionLocal.begin() as session:
        require_project(session, project_id)
        nodes = session.scalars(
            select(StoryNode).join(Chapter, Chapter.id == StoryNode.chapter_id)
            .where(Chapter.project_id == project_id, StoryNode.id.in_(positions))
        ).all() if positions else []
        if len(nodes) != len(positions):
            raise HTTPException(400, "Some nodes do not belong to this project")
        for node in nodes:
            node.position_x, node.position_y = positions[node.id]
        project = session.get(Project, project_id)
        if project and nodes:
            project.updated_at = now_iso()
    return {"updated": len(positions)}


@app.post("/api/projects/{project_id}/imports/preview")
def preview_story_import(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Parse Mermaid flowcharts or a chapter outline into an import plan without writing anything."""
    try:
        plan = parse_story_document(
            str(payload.get("text") or ""), str(payload.get("title") or "匯入的劇情"), str(payload.get("format") or "auto"),
        )
    except MermaidParseError as exc:
        raise HTTPException(422, str(exc)) from exc
    with SessionLocal() as session:
        require_project(session, project_id)
        known_characters = set(session.scalars(select(Character.name).where(Character.project_id == project_id)))
        known_locations = set(session.scalars(select(Location.name).where(Location.project_id == project_id)))
    wanted = [name for diagram in plan["diagrams"] for node in diagram["nodes"] for name in node.get("character_names", [])]
    places = [node.get("location_name", "") for diagram in plan["diagrams"] for node in diagram["nodes"]]
    plan["missing_characters"] = [name for name in dict.fromkeys(wanted) if name not in known_characters]
    plan["matched_character_count"] = len({name for name in wanted if name in known_characters})
    plan["missing_locations"] = [name for name in dict.fromkeys(places) if name and name not in known_locations]
    return plan


@app.post("/api/projects/{project_id}/imports/mermaid/preview")
def preview_mermaid_import(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return preview_story_import(project_id, {**payload, "format": "mermaid"})


EFFECT_OPERATIONS = {"set", "toggle", "add", "subtract"}
VARIABLE_TYPES = {"boolean", "integer", "string"}
IMPORT_SOURCE_LABELS = {"outline": "大綱", "mermaid": "Mermaid 流程圖", "agent": "AI 代理"}


def clean_import_edge(edge: Any) -> dict[str, str]:
    if not isinstance(edge, dict):
        raise HTTPException(400, "Invalid edge")
    edge_type = str(edge.get("edge_type") or "normal")
    if edge_type not in EDGE_TYPE_LABELS:
        raise HTTPException(400, f"Invalid edge type: {edge_type}")
    return {
        "source": str(edge.get("source") or ""), "target": str(edge.get("target") or ""), "edge_type": edge_type,
        "label": str(edge.get("label") or "")[:200],
        "condition_expression": str(edge.get("condition_expression") or "").strip()[:500],
    }


def validated_import_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate an import plan. Returns included chapters, cross-chapter links and declared variables."""
    diagrams = payload.get("diagrams")
    if not isinstance(diagrams, list):
        raise HTTPException(400, "diagrams must be a list")
    result: list[dict[str, Any]] = []
    keys_by_index: dict[int, set[str]] = {}
    total_nodes = 0
    for index, diagram in enumerate(diagrams):
        if not isinstance(diagram, dict) or not diagram.get("include", True):
            continue
        title = str(diagram.get("title") or "").strip()[:120]
        if not title:
            raise HTTPException(400, "Each imported chapter needs a title")
        nodes = diagram.get("nodes")
        edges = diagram.get("edges") or []
        if not isinstance(nodes, list) or not nodes or not isinstance(edges, list):
            raise HTTPException(400, f"「{title}」沒有可匯入的節點")
        keys: set[str] = set()
        clean_nodes: list[dict[str, Any]] = []
        positioned = all(isinstance(node, dict) and node.get("position_x") is not None and node.get("position_y") is not None for node in nodes)
        for node in nodes:
            if not isinstance(node, dict):
                raise HTTPException(400, "Invalid node")
            key = str(node.get("key") or "").strip()
            if not key or key in keys:
                raise HTTPException(400, f"「{title}」的節點代號重複或空白")
            keys.add(key)
            node_type = str(node.get("node_type") or "scene")
            if node_type not in ALLOWED_NODE_TYPES or node_type == "info":
                raise HTTPException(400, f"Invalid node type: {node_type}")
            try:
                x = round(float(node.get("position_x") or 0)) if positioned else 0
                y = round(float(node.get("position_y") or 0)) if positioned else 0
            except (TypeError, ValueError) as exc:
                raise HTTPException(400, "Invalid node position") from exc
            raw_names = node.get("character_names") or []
            raw_effects = node.get("effects") or []
            if not isinstance(raw_names, list) or not isinstance(raw_effects, list):
                raise HTTPException(400, "character_names and effects must be lists")
            effects: list[dict[str, str]] = []
            for effect in raw_effects[:40]:
                if not isinstance(effect, dict) or not str(effect.get("variable") or "").strip():
                    raise HTTPException(400, f"{key} 的旗標效果缺少變數名稱")
                operation = str(effect.get("operation") or "set")
                timing = str(effect.get("timing") or "exit")
                if operation not in EFFECT_OPERATIONS or timing not in {"enter", "exit"}:
                    raise HTTPException(400, f"{key} 的旗標效果操作或時機不正確")
                effects.append({"variable": str(effect["variable"]).strip()[:80], "operation": operation, "value": "" if operation == "toggle" else str(effect.get("value") if effect.get("value") is not None else "")[:200], "timing": timing})
            clean_nodes.append({
                "key": key, "node_type": node_type, "position_x": x, "position_y": y,
                "title": str(node.get("title") or key).strip()[:200] or key,
                "summary": str(node.get("summary") or "")[:4000],
                "purpose": str(node.get("purpose") or "")[:2000],
                "developer_notes": str(node.get("developer_notes") or "")[:4000],
                "condition_expression": str(node.get("condition_expression") or "").strip()[:500],
                "character_names": list(dict.fromkeys(str(name).strip()[:60] for name in raw_names[:40] if str(name).strip())),
                "time": str(node.get("time") or "").strip()[:120],
                "location_name": str(node.get("location_name") or "").strip()[:120],
                "effects": effects,
            })
        clean_edges = [clean_import_edge(edge) for edge in edges]
        for edge in clean_edges:
            if edge["source"] not in keys or edge["target"] not in keys or edge["source"] == edge["target"]:
                raise HTTPException(400, f"「{title}」有連線指向不存在的節點：{edge['source']} → {edge['target']}")
        total_nodes += len(clean_nodes)
        keys_by_index[index] = keys
        direction = "DOWN" if str(diagram.get("direction") or "RIGHT").upper() == "DOWN" else "RIGHT"
        result.append({
            "index": index, "title": title, "summary": str(diagram.get("summary") or "")[:4000], "direction": direction,
            "positioned": positioned, "nodes": clean_nodes, "edges": clean_edges,
        })
    if not result:
        raise HTTPException(400, "沒有勾選任何要匯入的流程圖")
    if total_nodes > 1500:
        raise HTTPException(400, "一次最多匯入 1500 個節點")
    links: list[dict[str, Any]] = []
    for link in payload.get("links") or []:
        if not isinstance(link, dict):
            raise HTTPException(400, "Invalid link")
        clean = clean_import_edge(link)
        try:
            source_chapter, target_chapter = int(link.get("source_chapter")), int(link.get("target_chapter"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "Each cross-chapter link needs source_chapter and target_chapter") from exc
        if source_chapter not in keys_by_index or target_chapter not in keys_by_index:
            continue
        if clean["source"] not in keys_by_index[source_chapter] or clean["target"] not in keys_by_index[target_chapter]:
            raise HTTPException(400, f"跨章連線指向不存在的節點：{clean['source']} → {clean['target']}")
        links.append({**clean, "source_chapter": source_chapter, "target_chapter": target_chapter})
    variables: list[dict[str, str]] = []
    for variable in payload.get("variables") or []:
        if not isinstance(variable, dict) or not str(variable.get("name") or "").strip():
            raise HTTPException(400, "Each variable needs a name")
        data_type = str(variable.get("data_type") or "boolean")
        if data_type not in VARIABLE_TYPES:
            raise HTTPException(400, f"Invalid variable type: {data_type}")
        default = {"boolean": "false", "integer": "0", "string": ""}[data_type]
        variables.append({
            "name": str(variable["name"]).strip()[:80], "data_type": data_type,
            "initial_value": str(variable.get("initial_value") if variable.get("initial_value") is not None else default)[:200],
            "description": str(variable.get("description") or "")[:1000],
        })
    return {"diagrams": result, "links": links, "variables": variables}


def validated_import_diagrams(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return validated_import_plan(payload)["diagrams"]


def next_readable_ids(existing: list[str]) -> dict[str, int]:
    highest: dict[str, int] = {}
    for readable_id in existing:
        match = re.fullmatch(r"([A-Za-z]+)(\d+)", readable_id or "")
        if match:
            prefix = match.group(1).upper()
            highest[prefix] = max(highest.get(prefix, 0), int(match.group(2)))
    return highest


def place_unpositioned_diagrams(session: Session, project_id: str, diagrams: list[dict[str, Any]]) -> None:
    """Give coordinates to chapters that arrived without them, stacked below the existing route map."""
    if all(diagram["positioned"] for diagram in diagrams):
        return
    existing = session.execute(
        select(func.min(StoryNode.position_x), func.max(StoryNode.position_y))
        .join(Chapter, Chapter.id == StoryNode.chapter_id).where(Chapter.project_id == project_id)
    ).one()
    origin_x = int(existing[0] or 0)
    cursor_y = int(existing[1]) + 320 if existing[1] is not None else 0
    for diagram in diagrams:
        if diagram["positioned"]:
            cursor_y = max(cursor_y, max(node["position_y"] for node in diagram["nodes"]) + 320)
            continue
        positions, _, height = layered_layout(
            [node["key"] for node in diagram["nodes"]],
            [(edge["source"], edge["target"]) for edge in diagram["edges"]],
            diagram["direction"],
        )
        for node in diagram["nodes"]:
            x, y = positions[node["key"]]
            node["position_x"], node["position_y"] = origin_x + x, cursor_y + y
        cursor_y += height + 220


@app.post("/api/projects/{project_id}/imports/mermaid")
def commit_mermaid_import(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return commit_story_import(project_id, {**payload, "format": "mermaid"})


@app.post("/api/projects/{project_id}/imports")
def commit_story_import(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Write a confirmed import plan: new chapters, nodes, links, flags and (optionally) missing character cards."""
    plan = validated_import_plan(payload)
    diagrams = plan["diagrams"]
    source = IMPORT_SOURCE_LABELS.get(str(payload.get("format") or ""), "Mermaid 流程圖")
    connect_chapters = bool(payload.get("connect_chapters"))
    create_missing_characters = bool(payload.get("create_missing_characters"))
    with SessionLocal() as session:
        require_project(session, project_id)
        known_variables = set(session.scalars(select(Variable.name).where(Variable.project_id == project_id)))
    declared = {variable["name"] for variable in plan["variables"]}
    missing_variables = sorted({
        effect["variable"] for diagram in diagrams for node in diagram["nodes"] for effect in node["effects"]
    } - known_variables - declared)
    if missing_variables:
        raise HTTPException(400, f"旗標效果使用了未定義的變數：{'、'.join(missing_variables)}。請在 variables 中宣告。")
    backup = create_project_backup(project_id, "pre_import", force=True)
    created_characters: list[str] = []
    created_chapters: list[str] = []
    created_nodes: list[str] = []
    created_variables: list[str] = []
    edge_count = 0
    with SessionLocal.begin() as session:
        existing_ids = list(session.scalars(
            select(StoryNode.readable_id).join(Chapter, Chapter.id == StoryNode.chapter_id).where(Chapter.project_id == project_id)
        ))
        counters = next_readable_ids(existing_ids)
        place_unpositioned_diagrams(session, project_id, diagrams)
        sort_order = max(session.scalars(select(Chapter.sort_order).where(Chapter.project_id == project_id)).all(), default=-1)
        character_ids = {item.name: item.id for item in session.scalars(select(Character).where(Character.project_id == project_id))}
        location_by_name = {item.name: item for item in session.scalars(select(Location).where(Location.project_id == project_id))}
        variable_by_name = {item.name: item for item in session.scalars(select(Variable).where(Variable.project_id == project_id))}
        for item in plan["variables"]:
            if item["name"] not in variable_by_name:
                variable = Variable(id=f"var-{uuid.uuid4()}", project_id=project_id, **item)
                session.add(variable)
                variable_by_name[item["name"]] = variable
                created_variables.append(variable.id)
        if create_missing_characters:
            for name in dict.fromkeys(name for diagram in diagrams for node in diagram["nodes"] for name in node["character_names"]):
                if name not in character_ids:
                    character = Character(id=f"character-{uuid.uuid4()}", project_id=project_id, name=name, role="", description="", notes=f"由{source}匯入建立", status="draft")
                    session.add(character)
                    character_ids[name] = character.id
                    created_characters.append(character.id)
        session.flush()
        chapter_ends: list[tuple[str, str]] = []
        node_ids_by_chapter: dict[int, dict[str, str]] = {}
        for diagram in diagrams:
            sort_order += 1
            chapter = Chapter(id=f"chapter-{uuid.uuid4()}", project_id=project_id, title=diagram["title"], summary=diagram["summary"] or f"由{source}匯入", sort_order=sort_order, status="draft")
            session.add(chapter)
            created_chapters.append(chapter.id)
            node_ids: dict[str, str] = {}
            for item in diagram["nodes"]:
                prefix = NODE_TYPE_PREFIXES[item["node_type"]]
                counters[prefix] = counters.get(prefix, 0) + 1
                location = location_by_name.get(item["location_name"])
                node = StoryNode(
                    id=f"node-{uuid.uuid4()}", chapter_id=chapter.id, readable_id=f"{prefix}{counters[prefix]:03d}",
                    node_type=item["node_type"], title=item["title"], summary=item["summary"], purpose=item["purpose"], status="draft",
                    position_x=item["position_x"], position_y=item["position_y"], location_id=location.id if location else None,
                    location=location.name if location else item["location_name"], time=item["time"],
                    characters="", developer_notes=item["developer_notes"], cover_url="", condition_expression=item["condition_expression"],
                )
                session.add(node)
                session.flush()
                names = item["character_names"]
                linked = [character_ids[name] for name in names if name in character_ids]
                if linked:
                    replace_node_character_links(session, node, linked, project_id)
                if len(linked) != len(names):
                    node.characters = "、".join(names)
                for order, effect in enumerate(item["effects"], start=1):
                    session.add(VariableEffect(
                        id=f"effect-{uuid.uuid4()}", node_id=node.id, variable_id=variable_by_name[effect["variable"]].id,
                        sort_order=order, operation=effect["operation"], value=effect["value"], timing=effect["timing"],
                    ))
                node_ids[item["key"]] = node.id
                created_nodes.append(node.id)
            session.flush()
            for node_id in node_ids.values():
                record_node_revision(session, node_id, f"由{source}匯入建立")
            node_ids_by_chapter[diagram["index"]] = node_ids
            chapter_ends.append((node_ids[diagram["nodes"][0]["key"]], node_ids[diagram["nodes"][-1]["key"]]))
            for edge in diagram["edges"]:
                session.add(StoryEdge(
                    id=f"edge-{uuid.uuid4()}", source_node_id=node_ids[edge["source"]], target_node_id=node_ids[edge["target"]],
                    label=edge["label"], edge_type=edge["edge_type"], condition_expression=edge["condition_expression"],
                ))
                edge_count += 1
        for link in plan["links"]:
            session.add(StoryEdge(
                id=f"edge-{uuid.uuid4()}", source_node_id=node_ids_by_chapter[link["source_chapter"]][link["source"]],
                target_node_id=node_ids_by_chapter[link["target_chapter"]][link["target"]],
                label=link["label"], edge_type=link["edge_type"], condition_expression=link["condition_expression"],
            ))
            edge_count += 1
        if connect_chapters:
            for (_, previous_end), (next_start, _) in zip(chapter_ends, chapter_ends[1:]):
                session.add(StoryEdge(id=f"edge-{uuid.uuid4()}", source_node_id=previous_end, target_node_id=next_start, label="", edge_type="normal", condition_expression=""))
                edge_count += 1
        project = session.get(Project, project_id)
        if project:
            project.updated_at = now_iso()
    return {
        "chapter_ids": created_chapters, "node_ids": created_nodes, "edge_count": edge_count,
        "character_ids": created_characters, "variable_ids": created_variables, "backup_id": backup.get("id"),
    }


@app.get("/api/nodes/{node_id}/document")
def get_document(node_id: str) -> dict[str, Any]:
    with SessionLocal() as session:
        if not session.get(StoryNode, node_id):
            raise HTTPException(404, "Node not found")
        document = session.get(NodeDocument, node_id)
        if not document:
            return {"node_id": node_id, "tiptap_json": {"type": "doc", "content": []}, "plain_text": ""}
        return {"node_id": node_id, "tiptap_json": json.loads(document.tiptap_json), "plain_text": document.plain_text}


@app.put("/api/nodes/{node_id}/document")
def put_document(node_id: str, payload: dict[str, Any]) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        node = session.get(StoryNode, node_id)
        if not node:
            raise HTTPException(404, "Node not found")
        document = session.get(NodeDocument, node_id)
        if not document:
            document = NodeDocument(node_id=node_id)
            session.add(document)
        tiptap_json = payload.get("tiptap_json", {"type": "doc", "content": []})
        document.tiptap_json = json.dumps(tiptap_json, ensure_ascii=False)
        document.plain_text = payload.get("plain_text", "")
        document.updated_at = now_iso()
        for usage in session.scalars(select(AssetUsage).where(AssetUsage.entity_type == "story_node", AssetUsage.entity_id == node_id, AssetUsage.usage_role == "body_inline")):
            session.delete(usage)
        image_names: set[str] = set()
        stack = [tiptap_json]
        while stack:
            current = stack.pop()
            if not isinstance(current, dict):
                continue
            if current.get("type") == "image":
                src = str(current.get("attrs", {}).get("src", ""))
                if src.startswith("/project-assets/"):
                    image_names.add(Path(src.split("?", 1)[0]).name)
            stack.extend(current.get("content", []))
        chapter = session.get(Chapter, node.chapter_id)
        if chapter and image_names:
            for asset in session.scalars(select(Asset).where(Asset.project_id == chapter.project_id)):
                if Path(asset.web_path).name in image_names:
                    session.add(AssetUsage(id=f"usage-{uuid.uuid4()}", asset_id=asset.id, entity_type="story_node", entity_id=node_id, usage_role="body_inline"))
        record_node_revision(session, node_id, "劇情正文已更新")
    return {"ok": True}


@app.get("/api/nodes/{node_id}/script-blocks")
def get_script_blocks(node_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as session:
        blocks = session.scalars(select(ScriptBlock).where(ScriptBlock.node_id == node_id).order_by(ScriptBlock.sort_order))
        return [row_dict(block, SCRIPT_FIELDS) for block in blocks]


@app.put("/api/nodes/{node_id}/script-blocks")
def put_script_blocks(node_id: str, payload: list[dict[str, Any]]) -> dict[str, int]:
    with SessionLocal.begin() as session:
        if not session.get(StoryNode, node_id):
            raise HTTPException(404, "Node not found")
        for block in session.scalars(select(ScriptBlock).where(ScriptBlock.node_id == node_id)):
            session.delete(block)
        session.flush()
        for index, item in enumerate(payload):
            values = {field: item.get(field, "") for field in SCRIPT_FIELDS}
            values["node_id"] = node_id
            values["sort_order"] = index + 1
            values["id"] = values.get("id") or f"script-{uuid.uuid4()}"
            session.add(ScriptBlock(**values))
        record_node_revision(session, node_id, "開發腳本已更新")
    return {"count": len(payload)}


@app.get("/api/projects/{project_id}/revisions")
def get_project_revisions(
    project_id: str,
    q: str = "",
    reason: str = "",
    chapter_id: str = "",
    node_id: str = "",
    limit: int = 80,
    offset: int = 0,
) -> dict[str, Any]:
    allowed_reasons = {"automatic", "manual", "pre_restore", "restore"}
    if reason and reason not in allowed_reasons:
        raise HTTPException(400, "Invalid revision reason")
    capped_limit = max(1, min(limit, 200))
    safe_offset = max(0, offset)
    with SessionLocal() as session:
        require_project(session, project_id)
        conditions = [Chapter.project_id == project_id]
        if reason:
            conditions.append(NodeRevision.reason == reason)
        if chapter_id:
            conditions.append(Chapter.id == chapter_id)
        if node_id:
            conditions.append(StoryNode.id == node_id)
        query = q.strip()
        if query:
            pattern = f"%{query}%"
            conditions.append(or_(
                StoryNode.readable_id.ilike(pattern),
                StoryNode.title.ilike(pattern),
                NodeRevision.summary.ilike(pattern),
            ))

        joins = (
            select(NodeRevision, StoryNode, Chapter)
            .join(StoryNode, NodeRevision.node_id == StoryNode.id)
            .join(Chapter, StoryNode.chapter_id == Chapter.id)
            .where(*conditions)
        )
        total = session.scalar(
            select(func.count(NodeRevision.id))
            .join(StoryNode, NodeRevision.node_id == StoryNode.id)
            .join(Chapter, StoryNode.chapter_id == Chapter.id)
            .where(*conditions)
        ) or 0
        rows = session.execute(
            joins.order_by(NodeRevision.created_at.desc(), NodeRevision.sequence.desc())
            .offset(safe_offset).limit(capped_limit)
        ).all()
        return {
            "items": [project_revision_payload(revision, node, chapter) for revision, node, chapter in rows],
            "total": total,
            "limit": capped_limit,
            "offset": safe_offset,
        }


@app.get("/api/nodes/{node_id}/revisions")
def get_node_revisions(node_id: str, limit: int = 50) -> list[dict[str, Any]]:
    with SessionLocal() as session:
        if not session.get(StoryNode, node_id):
            raise HTTPException(404, "Node not found")
        revisions = session.scalars(
            select(NodeRevision).where(NodeRevision.node_id == node_id)
            .order_by(NodeRevision.sequence.desc()).limit(max(1, min(limit, REVISION_RETENTION)))
        ).all()
        return [revision_payload(revision) for revision in revisions]


@app.get("/api/nodes/{node_id}/revisions/{revision_id}")
def get_node_revision(node_id: str, revision_id: str) -> dict[str, Any]:
    with SessionLocal() as session:
        revision = session.get(NodeRevision, revision_id)
        if not revision or revision.node_id != node_id:
            raise HTTPException(404, "Revision not found")
        return {
            **revision_payload(revision),
            "snapshot": json.loads(revision.snapshot_json),
            "current_snapshot": node_snapshot(session, node_id),
        }


@app.post("/api/nodes/{node_id}/revisions")
def post_node_revision(node_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        if not session.get(StoryNode, node_id):
            raise HTTPException(404, "Node not found")
        label = str((payload or {}).get("summary", "")).strip() or "手動建立版本"
        revision = record_node_revision(session, node_id, label, "manual", force=True)
    return revision_payload(revision)


@app.post("/api/nodes/{node_id}/revisions/{revision_id}/restore")
def restore_node_revision(node_id: str, revision_id: str) -> dict[str, Any]:
    with SessionLocal.begin() as session:
        revision = session.get(NodeRevision, revision_id)
        if not revision or revision.node_id != node_id:
            raise HTTPException(404, "Revision not found")
        record_node_revision(session, node_id, "還原前保護版本", "pre_restore", force=True)
        apply_node_snapshot(session, node_id, json.loads(revision.snapshot_json))
        restored = record_node_revision(
            session, node_id, f"已還原至版本 {revision.sequence}", "restore",
            force=True, restored_from_id=revision.id,
        )
    return {**revision_payload(restored), "snapshot": json.loads(restored.snapshot_json)}


def use_asset_in_node(session: Session, asset: Asset, entity_id: str, usage_role: str) -> None:
    node = session.get(StoryNode, entity_id)
    if not node:
        raise HTTPException(400, "Invalid node")
    chapter = session.get(Chapter, node.chapter_id)
    if not chapter or chapter.project_id != asset.project_id:
        raise HTTPException(400, "Asset and node belong to different projects")
    if usage_role == "cover":
        for old_usage in session.scalars(select(AssetUsage).where(AssetUsage.entity_type == "story_node", AssetUsage.entity_id == entity_id, AssetUsage.usage_role == "cover")):
            session.delete(old_usage)
        node.cover_url = f"/project-assets/{Path(asset.web_path).name}"
    existing = session.scalar(select(AssetUsage).where(AssetUsage.asset_id == asset.id, AssetUsage.entity_type == "story_node", AssetUsage.entity_id == entity_id, AssetUsage.usage_role == usage_role))
    if not existing:
        session.add(AssetUsage(id=f"usage-{uuid.uuid4()}", asset_id=asset.id, entity_type="story_node", entity_id=entity_id, usage_role=usage_role))


def asset_annotation_document(asset: Asset) -> dict[str, Any]:
    try:
        value = json.loads(asset.annotation_json or "{}")
    except json.JSONDecodeError:
        value = {}
    items = value.get("items", []) if isinstance(value, dict) else []
    return {
        "version": 1,
        "items": items if isinstance(items, list) else [],
        "updated_at": str(value.get("updated_at", "")) if isinstance(value, dict) else "",
    }


def asset_annotation_payload(asset: Asset) -> dict[str, Any]:
    document = asset_annotation_document(asset)
    return {
        "asset_id": asset.id,
        "name": asset.name,
        "url": f"/project-assets/{Path(asset.web_path).name}",
        "width": asset.width,
        "height": asset.height,
        "version": document["version"],
        "annotations": document["items"],
        "updated_at": document["updated_at"],
    }


def annotation_coordinate(item: dict[str, Any], key: str) -> float:
    try:
        value = float(item[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(400, f"Annotation {key} must be a number") from exc
    if not math.isfinite(value) or value < 0 or value > 1:
        raise HTTPException(400, f"Annotation {key} must be between 0 and 1")
    return round(value, 6)


def normalize_annotation(item: Any, index: int) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise HTTPException(400, "Each annotation must be an object")
    kind = str(item.get("type", ""))
    if kind not in ANNOTATION_TYPES:
        raise HTTPException(400, f"Unsupported annotation type: {kind or 'empty'}")
    annotation_id = str(item.get("id", "")).strip() or f"annotation-{uuid.uuid4()}"
    if len(annotation_id) > 100:
        raise HTTPException(400, "Annotation id is too long")
    color = str(item.get("color", "#ef4444"))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise HTTPException(400, "Annotation color must use #RRGGBB")
    normalized: dict[str, Any] = {
        "id": annotation_id,
        "type": kind,
        "color": color.lower(),
        "x": annotation_coordinate(item, "x"),
        "y": annotation_coordinate(item, "y"),
    }
    if kind == "arrow":
        normalized["x2"] = annotation_coordinate(item, "x2")
        normalized["y2"] = annotation_coordinate(item, "y2")
    if kind in {"rectangle", "blur"}:
        normalized["width"] = annotation_coordinate(item, "width")
        normalized["height"] = annotation_coordinate(item, "height")
        if normalized["width"] <= 0 or normalized["height"] <= 0:
            raise HTTPException(400, "Annotation size must be greater than zero")
        if normalized["x"] + normalized["width"] > 1.000001 or normalized["y"] + normalized["height"] > 1.000001:
            raise HTTPException(400, "Annotation rectangle must stay inside the image")
    if kind == "number":
        try:
            number = int(item.get("number", index + 1))
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "Annotation number must be an integer") from exc
        if number < 1 or number > 999:
            raise HTTPException(400, "Annotation number must be between 1 and 999")
        normalized["number"] = number
    if kind == "text":
        text_value = str(item.get("text", "")).strip()
        if not text_value:
            raise HTTPException(400, "Text annotation cannot be empty")
        if len(text_value) > 300:
            raise HTTPException(400, "Text annotation is too long")
        normalized["text"] = text_value
    return normalized


def cover_asset_for_node(session: Session, node_id: str) -> Asset | None:
    usage = session.scalar(select(AssetUsage).where(
        AssetUsage.entity_type == "story_node",
        AssetUsage.entity_id == node_id,
        AssetUsage.usage_role == "cover",
    ).limit(1))
    return session.get(Asset, usage.asset_id) if usage else None


def cover_annotations_for_node(session: Session, node_id: str) -> list[dict[str, Any]]:
    asset = cover_asset_for_node(session, node_id)
    return asset_annotation_document(asset)["items"] if asset else []


@app.post("/api/projects/{project_id}/assets/import")
async def import_asset(project_id: str, file: UploadFile = File(...), entity_id: str = Form(""), usage_role: str = Form("cover")) -> dict[str, Any]:
    data = await file.read()
    digest = hashlib.sha256(data).hexdigest()
    with SessionLocal.begin() as session:
        existing = session.scalar(select(Asset).where(Asset.project_id == project_id, Asset.hash == digest))
        if existing:
            if entity_id:
                use_asset_in_node(session, existing, entity_id, usage_role)
            return {"id": existing.id, "name": existing.name, "url": f"/project-assets/{Path(existing.web_path).name}", "duplicate": True}
        asset_id = f"asset-{uuid.uuid4()}"
        suffix = Path(file.filename or "image.png").suffix.lower() or ".png"
        original_name = f"{asset_id}{suffix}"
        original_path = ASSET_ORIGINALS / original_name
        original_path.write_bytes(data)
        with Image.open(original_path) as source:
            image = ImageOps.exif_transpose(source)
            width, height = image.size
            web = image.copy()
            web.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            web_name = f"{asset_id}.png" if image.mode in ("RGBA", "LA") else f"{asset_id}.jpg"
            web_path = ASSET_WEB / web_name
            if web_name.endswith(".jpg"):
                web.convert("RGB").save(web_path, quality=86, optimize=True)
            else:
                web.save(web_path, optimize=True)
            thumb = image.copy()
            thumb.thumbnail((320, 320), Image.Resampling.LANCZOS)
            thumb_name = f"{asset_id}-thumb.png" if thumb.mode in ("RGBA", "LA") else f"{asset_id}-thumb.jpg"
            thumb_path = ASSET_THUMBS / thumb_name
            if thumb_name.endswith(".jpg"):
                thumb.convert("RGB").save(thumb_path, quality=82, optimize=True)
            else:
                thumb.save(thumb_path, optimize=True)
        asset = Asset(id=asset_id, project_id=project_id, kind="scene", name=file.filename or original_name, relative_path=f"assets/originals/{original_name}", web_path=f"assets/web/{web_name}", thumbnail_path=f"assets/thumbnails/{thumb_name}", mime_type=file.content_type or mimetypes.guess_type(original_name)[0] or "application/octet-stream", width=width, height=height, hash=digest, status="draft")
        session.add(asset)
        if entity_id:
            use_asset_in_node(session, asset, entity_id, usage_role)
    return {"id": asset_id, "name": file.filename, "url": f"/project-assets/{web_name}", "duplicate": False}


@app.post("/api/assets/{asset_id}/use")
def use_asset(asset_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    entity_id = str(payload.get("entity_id", ""))
    usage_role = str(payload.get("usage_role", "cover"))
    if usage_role not in {"cover", "body_inline"}:
        raise HTTPException(400, "Unsupported usage role")
    with SessionLocal.begin() as session:
        asset = session.get(Asset, asset_id)
        if not asset:
            raise HTTPException(404, "Asset not found")
        use_asset_in_node(session, asset, entity_id, usage_role)
        url = f"/project-assets/{Path(asset.web_path).name}"
    return {"id": asset_id, "url": url, "usage_role": usage_role}


@app.get("/api/assets/{asset_id}/annotations")
def get_asset_annotations(asset_id: str) -> dict[str, Any]:
    with SessionLocal() as session:
        asset = session.get(Asset, asset_id)
        if not asset:
            raise HTTPException(404, "Asset not found")
        return asset_annotation_payload(asset)


@app.get("/api/nodes/{node_id}/cover-annotations")
def get_node_cover_annotations(node_id: str) -> dict[str, Any]:
    with SessionLocal() as session:
        if not session.get(StoryNode, node_id):
            raise HTTPException(404, "Node not found")
        asset = cover_asset_for_node(session, node_id)
        if not asset:
            raise HTTPException(404, "Node cover is not a managed asset")
        return asset_annotation_payload(asset)


@app.put("/api/assets/{asset_id}/annotations")
def put_asset_annotations(asset_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    items = payload.get("annotations", [])
    if not isinstance(items, list):
        raise HTTPException(400, "Annotations must be a list")
    if len(items) > 200:
        raise HTTPException(400, "An image can contain at most 200 annotations")
    normalized = [normalize_annotation(item, index) for index, item in enumerate(items)]
    updated_at = now_iso()
    with SessionLocal.begin() as session:
        asset = session.get(Asset, asset_id)
        if not asset:
            raise HTTPException(404, "Asset not found")
        asset.annotation_json = json.dumps({"version": 1, "items": normalized, "updated_at": updated_at}, ensure_ascii=False, separators=(",", ":"))
    with SessionLocal() as session:
        return asset_annotation_payload(session.get(Asset, asset_id))


@app.get("/api/projects/{project_id}/assets")
def list_assets(project_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as session:
        nodes = {node.id: node for node in session.scalars(select(StoryNode).join(Chapter).where(Chapter.project_id == project_id))}
        assets = list(session.scalars(select(Asset).where(Asset.project_id == project_id).order_by(Asset.name)))
        asset_ids = [asset.id for asset in assets]
        usages_by_asset: dict[str, list[AssetUsage]] = {asset_id: [] for asset_id in asset_ids}
        if asset_ids:
            usages = session.scalars(
                select(AssetUsage).where(AssetUsage.asset_id.in_(asset_ids)).order_by(AssetUsage.asset_id, AssetUsage.id)
            )
            for usage in usages:
                usages_by_asset[usage.asset_id].append(usage)
        result: list[dict[str, Any]] = []
        for asset in assets:
            result.append({
                "id": asset.id,
                "name": asset.name,
                "kind": asset.kind,
                "url": f"/project-assets/{Path(asset.web_path).name}",
                "thumbnail_url": f"/project-thumbnails/{Path(asset.thumbnail_path).name}",
                "width": asset.width,
                "height": asset.height,
                "status": asset.status,
                "annotation_count": len(asset_annotation_document(asset)["items"]),
                "usages": [{
                    "entity_id": usage.entity_id,
                    "usage_role": usage.usage_role,
                    "label": f"{nodes[usage.entity_id].readable_id} {nodes[usage.entity_id].title}" if usage.entity_id in nodes else usage.entity_id,
                } for usage in usages_by_asset[asset.id]],
            })
        return result


@app.delete("/api/assets/{asset_id}")
def delete_asset(asset_id: str) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        asset = session.get(Asset, asset_id)
        if not asset:
            raise HTTPException(404, "Asset not found")
        if session.scalar(select(AssetUsage.id).where(AssetUsage.asset_id == asset_id).limit(1)):
            raise HTTPException(409, "Asset is still in use")
        for relative in (asset.relative_path, asset.web_path, asset.thumbnail_path):
            path = (PROJECT_DIR / relative).resolve()
            if PROJECT_DIR.resolve() in path.parents and path.is_file():
                path.unlink()
        session.delete(asset)
    return {"ok": True}


@app.post("/api/assets/{asset_id}/replace")
async def replace_asset(asset_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    data = await file.read()
    if not data:
        raise HTTPException(400, "Empty file")
    with SessionLocal.begin() as session:
        asset = session.get(Asset, asset_id)
        if not asset:
            raise HTTPException(404, "Asset not found")
        try:
            with Image.open(io.BytesIO(data)) as source:
                image = ImageOps.exif_transpose(source)
                asset.width, asset.height = image.size
                original_path = PROJECT_DIR / asset.relative_path
                original_path.write_bytes(data)
                web_path = PROJECT_DIR / asset.web_path
                web = image.copy()
                web.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
                if web_path.suffix.lower() in (".jpg", ".jpeg"):
                    web.convert("RGB").save(web_path, quality=86, optimize=True)
                else:
                    web.save(web_path, optimize=True)
                thumb_path = PROJECT_DIR / asset.thumbnail_path
                thumb = image.copy()
                thumb.thumbnail((320, 320), Image.Resampling.LANCZOS)
                if thumb_path.suffix.lower() in (".jpg", ".jpeg"):
                    thumb.convert("RGB").save(thumb_path, quality=82, optimize=True)
                else:
                    thumb.save(thumb_path, optimize=True)
        except Exception as exc:
            raise HTTPException(400, "Replacement must be a readable image") from exc
        asset.name = file.filename or asset.name
        asset.mime_type = file.content_type or asset.mime_type
        asset.hash = hashlib.sha256(data).hexdigest()
        usages = list(session.scalars(select(AssetUsage).where(AssetUsage.asset_id == asset.id, AssetUsage.entity_type == "story_node")))
        url = f"/project-assets/{Path(asset.web_path).name}?v={asset.hash[:10]}"
        for usage in usages:
            node = session.get(StoryNode, usage.entity_id)
            if node and usage.usage_role == "cover":
                node.cover_url = url
    return {"id": asset.id, "name": asset.name, "url": url, "updated_usages": len(usages)}


@app.get("/api/nodes/{node_id}/attachments")
def list_attachments(node_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as session:
        rows = session.scalars(select(Attachment).where(Attachment.node_id == node_id).order_by(Attachment.created_at))
        return [{**row_dict(item, ATTACHMENT_FIELDS), "download_url": f"/api/attachments/{item.id}/download"} for item in rows]


@app.post("/api/nodes/{node_id}/attachments")
async def upload_attachment(node_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    data = await file.read()
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(413, "Attachment exceeds 50 MB")
    safe_name = Path(file.filename or "attachment.bin").name
    attachment_id = f"attachment-{uuid.uuid4()}"
    stored_name = f"{attachment_id}-{safe_name}"
    path = ATTACHMENTS / stored_name
    with SessionLocal.begin() as session:
        if not session.get(StoryNode, node_id):
            raise HTTPException(404, "Node not found")
        path.write_bytes(data)
        item = Attachment(
            id=attachment_id,
            node_id=node_id,
            name=safe_name,
            relative_path=f"attachments/{stored_name}",
            mime_type=file.content_type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream",
            size=len(data),
            hash=hashlib.sha256(data).hexdigest(),
        )
        session.add(item)
    return {**row_dict(item, ATTACHMENT_FIELDS), "download_url": f"/api/attachments/{item.id}/download"}


@app.get("/api/attachments/{attachment_id}/download")
def download_attachment(attachment_id: str) -> FileResponse:
    with SessionLocal() as session:
        item = session.get(Attachment, attachment_id)
        if not item:
            raise HTTPException(404, "Attachment not found")
        path = (PROJECT_DIR / item.relative_path).resolve()
        if PROJECT_DIR.resolve() not in path.parents or not path.is_file():
            raise HTTPException(404, "Attachment file missing")
        return FileResponse(path, media_type=item.mime_type, filename=item.name)


@app.delete("/api/attachments/{attachment_id}")
def delete_attachment(attachment_id: str) -> dict[str, bool]:
    with SessionLocal.begin() as session:
        item = session.get(Attachment, attachment_id)
        if not item:
            raise HTTPException(404, "Attachment not found")
        path = PROJECT_DIR / item.relative_path
        if path.is_file():
            path.unlink()
        session.delete(item)
    return {"ok": True}


def project_issues(data: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = data["nodes"]
    edges = data["edges"]
    node_ids = {node["id"] for node in nodes}
    incoming = {node_id: 0 for node_id in node_ids}
    outgoing: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    # Each issue keeps a Chinese `message` and adds `params` so clients can render it in other languages.
    issues: list[dict[str, Any]] = []
    for edge in edges:
        source, target = edge["source_node_id"], edge["target_node_id"]
        if source not in node_ids or target not in node_ids:
            issues.append({"code": "失效跳轉", "severity": "error", "entity_id": source if source in node_ids else target, "message": f"連線 {edge['id']} 指向不存在的節點。", "params": {"edge": edge["id"]}})
            continue
        if edge.get("edge_type") in NON_FLOW_EDGE_TYPES:
            continue
        outgoing[source].append(target)
        incoming[target] += 1
    formal_nodes = [node for node in nodes if node["node_type"] not in NON_FLOW_NODE_TYPES]
    starts = [node["id"] for node in formal_nodes if node["readable_id"] == "SC001"] or ([formal_nodes[0]["id"]] if formal_nodes else [])
    for node in nodes:
        if node["node_type"] not in ALLOWED_NODE_TYPES:
            issues.append({"code": "未知節點類型", "severity": "error", "entity_id": node["id"], "message": f"{node['readable_id']} 使用不支援的節點類型「{node['node_type']}」。", "params": {"id": node["readable_id"], "type": node["node_type"]}})
        if incoming[node["id"]] == 0 and node["id"] not in starts and node["node_type"] not in NON_FLOW_NODE_TYPES:
            issues.append({"code": "孤立節點", "severity": "warning", "entity_id": node["id"], "message": f"{node['readable_id']} {node['title']} 沒有任何入口。", "params": {"id": node["readable_id"], "title": node["title"]}})
        if not outgoing[node["id"]] and node["node_type"] not in ({"ending"} | NON_FLOW_NODE_TYPES):
            issues.append({"code": "死路", "severity": "warning", "entity_id": node["id"], "message": f"{node['readable_id']} {node['title']} 不是結局但沒有出口。", "params": {"id": node["readable_id"], "title": node["title"]}})
    reachable: set[str] = set()
    stack = starts[:]
    while stack:
        current = stack.pop()
        if current in reachable:
            continue
        reachable.add(current)
        stack.extend(outgoing.get(current, []))
    for node in nodes:
        if node["node_type"] == "ending" and node["id"] not in reachable:
            issues.append({"code": "不可達結局", "severity": "error", "entity_id": node["id"], "message": f"從起始節點無法到達 {node['readable_id']}。", "params": {"id": node["readable_id"]}})
    known_variables = {variable["name"]: variable for variable in data["variables"]}
    referenced_variables: set[str] = set()
    expressions = [(edge.get("source_node_id"), edge.get("condition_expression", "")) for edge in edges]
    expressions += [(node["id"], node.get("condition_expression", "")) for node in nodes]
    for entity_id, expression in expressions:
        for name in re.findall(r"[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*", expression):
            if name.lower() in {"true", "false", "and", "or", "not"}:
                continue
            if name not in known_variables:
                issues.append({"code": "未定義變數", "severity": "warning", "entity_id": entity_id, "message": f"條件引用了尚未定義的變數「{name}」。", "params": {"name": name}})
            else:
                referenced_variables.add(name)
    changed_variable_ids = {effect["variable_id"] for effect in data.get("variable_effects", [])}
    for name in sorted(referenced_variables):
        variable = known_variables[name]
        if variable["id"] not in changed_variable_ids:
            issues.append({
                "code": "變數未被修改", "severity": "info", "entity_id": variable["id"],
                "message": f"條件使用了「{name}」，但目前沒有任何節點修改它；流程只會使用初始值。",
                "params": {"name": name},
            })
    visiting: set[str] = set()
    visited: set[str] = set()
    cycle_nodes: set[str] = set()
    def visit(node_id: str) -> None:
        if node_id in visiting:
            cycle_nodes.add(node_id)
            return
        if node_id in visited:
            return
        visiting.add(node_id)
        for target in outgoing.get(node_id, []):
            visit(target)
        visiting.remove(node_id)
        visited.add(node_id)
    for node_id in node_ids:
        visit(node_id)
    for node_id in cycle_nodes:
        issues.append({"code": "循環", "severity": "info", "entity_id": node_id, "message": "此路線包含循環，發布前請確認是刻意設計。", "params": {}})
    seen: set[str] = set()
    for node in nodes:
        if node["readable_id"] in seen:
            issues.append({"code": "編號重複", "severity": "error", "entity_id": node["id"], "message": f"節點編號 {node['readable_id']} 重複。", "params": {"id": node["readable_id"]}})
        seen.add(node["readable_id"])
    unique: list[dict[str, Any]] = []
    keys: set[tuple[str, str, str]] = set()
    for issue in issues:
        key = (issue["code"], issue.get("entity_id", ""), issue["message"])
        if key not in keys:
            keys.add(key)
            unique.append(issue)
    return unique


@app.post("/api/projects/{project_id}/validate")
def validate(project_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as session:
        return project_issues(graph_data(session, project_id))


def file_data_uri(url: str) -> str:
    if not url:
        return ""
    if url.startswith("/assets/"):
        path = FRONTEND_ASSETS / Path(url.split("?", 1)[0]).name
    elif url.startswith("/project-assets/"):
        path = ASSET_WEB / Path(url.split("?", 1)[0]).name
    else:
        return url
    if not path.exists():
        return ""
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def figma_publish_payload(session: Session, project_id: str) -> dict[str, Any]:
    graph = graph_data(session, project_id)
    chapter_titles = {chapter["id"]: chapter["title"] for chapter in graph["chapters"]}
    published_at = datetime.now().astimezone().isoformat(timespec="seconds")
    for node in graph["nodes"]:
        cover_asset = cover_asset_for_node(session, node["id"])
        node["cover_annotations"] = asset_annotation_document(cover_asset)["items"] if cover_asset else []
        node["cover_width"] = cover_asset.width if cover_asset else 0
        node["cover_height"] = cover_asset.height if cover_asset else 0
        cover_data_url = file_data_uri(str(node.pop("cover_url", "")))
        node["cover_data_url"] = cover_data_url if cover_data_url.startswith("data:image/") else ""
        node["chapter_title"] = chapter_titles.get(node["chapter_id"], "")
        document = session.get(NodeDocument, node["id"])
        document_text = re.sub(r"\s+", " ", document.plain_text if document else "").strip()
        node["document_excerpt"] = document_text[:180] + ("…" if len(document_text) > 180 else "")
    payload: dict[str, Any] = {
        "format": "arcadv-figma-publish",
        "version": 1,
        "published_at": published_at,
        "project": graph["project"],
        "chapters": graph["chapters"],
        "nodes": graph["nodes"],
        "edges": graph["edges"],
        "variables": graph["variables"],
        "variable_effects": graph["variable_effects"],
        "canvas": {"node_width": 260, "node_height": 180, "padding": 120},
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    payload["revision"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return payload


@app.post("/api/projects/{project_id}/publishes/figma")
def publish_to_figma(project_id: str) -> dict[str, Any]:
    with SessionLocal() as session:
        payload = figma_publish_payload(session, project_id)
    temporary = FIGMA_LATEST_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(FIGMA_LATEST_FILE)
    return {
        "project_name": payload["project"]["name"],
        "published_at": payload["published_at"],
        "revision": payload["revision"],
        "node_count": len(payload["nodes"]),
        "edge_count": len(payload["edges"]),
        "receiver_endpoint": "/api/figma/publish/latest",
        "figma_url": "https://www.figma.com/files/drafts",
    }


@app.get("/api/figma/publish/latest")
def get_latest_figma_publish() -> dict[str, Any]:
    if not FIGMA_LATEST_FILE.is_file():
        raise HTTPException(404, "尚未從敘事工坊發佈任何 Figma 快照")
    try:
        payload = json.loads(FIGMA_LATEST_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(500, "Figma 發佈快照已損壞，請重新發佈") from exc
    if payload.get("format") != "arcadv-figma-publish" or payload.get("version") != 1:
        raise HTTPException(409, "Figma 發佈格式不相容，請重新發佈")
    return payload


def tiptap_html(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    node_type = node.get("type", "")
    if node_type == "text":
        value = html.escape(str(node.get("text", "")))
        for mark in node.get("marks", []):
            mark_type = mark.get("type")
            if mark_type == "bold": value = f"<strong>{value}</strong>"
            elif mark_type == "italic": value = f"<em>{value}</em>"
            elif mark_type == "underline": value = f"<u>{value}</u>"
            elif mark_type == "link": value = f'<a href="{html.escape(str(mark.get("attrs", {}).get("href", "")))}">{value}</a>'
        return value
    children = "".join(tiptap_html(child) for child in node.get("content", []))
    if node_type == "doc": return children
    if node_type == "paragraph": return f"<p>{children or '<br>'}</p>"
    if node_type == "heading": return f"<h{int(node.get('attrs', {}).get('level', 2))}>{children}</h{int(node.get('attrs', {}).get('level', 2))}>"
    if node_type == "table": return f"<table>{children}</table>"
    if node_type == "tableRow": return f"<tr>{children}</tr>"
    if node_type == "tableHeader": return f"<th>{children}</th>"
    if node_type == "tableCell": return f"<td>{children}</td>"
    if node_type == "bulletList": return f"<ul>{children}</ul>"
    if node_type == "orderedList": return f"<ol>{children}</ol>"
    if node_type == "listItem": return f"<li>{children}</li>"
    if node_type == "blockquote": return f"<blockquote>{children}</blockquote>"
    if node_type == "hardBreak": return "<br>"
    if node_type == "image":
        attrs = node.get("attrs", {})
        src = file_data_uri(str(attrs.get("src", "")))
        alt = html.escape(str(attrs.get("alt", "")))
        return f'<figure><img src="{src}" alt="{alt}">{f"<figcaption>{alt}</figcaption>" if alt else ""}</figure>'
    return children


def export_payload(session: Session, project_id: str) -> dict[str, Any]:
    data = graph_data(session, project_id)
    variable_by_id = {item["id"]: item for item in data["variables"]}
    effects_by_node: dict[str, list[dict[str, Any]]] = {}
    for effect in data["variable_effects"]:
        variable = variable_by_id.get(effect["variable_id"], {})
        effects_by_node.setdefault(effect["node_id"], []).append({
            **effect,
            "variable_name": variable.get("name", "未知變數"),
            "variable_type": variable.get("data_type", ""),
        })
    for node in data["nodes"]:
        node["type_label"] = NODE_TYPE_LABELS.get(node["node_type"], node["node_type"])
        cover_asset = cover_asset_for_node(session, node["id"])
        node["cover_annotations"] = asset_annotation_document(cover_asset)["items"] if cover_asset else []
        node["cover_width"] = cover_asset.width if cover_asset else 0
        node["cover_height"] = cover_asset.height if cover_asset else 0
        node["cover_url"] = file_data_uri(node.get("cover_url", ""))
        document = session.get(NodeDocument, node["id"])
        node["document"] = document.plain_text if document else ""
        node["document_html"] = tiptap_html(json.loads(document.tiptap_json)) if document else ""
        blocks = session.scalars(select(ScriptBlock).where(ScriptBlock.node_id == node["id"]).order_by(ScriptBlock.sort_order))
        node["scripts"] = [row_dict(block, SCRIPT_FIELDS) for block in blocks]
        node["variable_effects"] = effects_by_node.get(node["id"], [])
        node["attachments"] = []
        for attachment in session.scalars(select(Attachment).where(Attachment.node_id == node["id"]).order_by(Attachment.created_at)):
            path = PROJECT_DIR / attachment.relative_path
            if path.is_file():
                node["attachments"].append({
                    "name": attachment.name,
                    "size": attachment.size,
                    "data_url": f"data:{attachment.mime_type};base64,{base64.b64encode(path.read_bytes()).decode()}",
                })
    data["exported_at"] = datetime.now().isoformat(timespec="minutes")
    return data


PLAYTHROUGH_ENGINE_PATH = BUNDLE_ROOT / "backend" / "app" / "playthrough_engine.mjs"


def playthrough_engine_script() -> str:
    """Inline the shared ES-module playthrough engine as a classic script exposing ``ArcPlaythrough``."""
    source = PLAYTHROUGH_ENGINE_PATH.read_text(encoding="utf-8")
    names = re.findall(r"^export function (\w+)", source, flags=re.MULTILINE)
    body = re.sub(r"^export function ", "function ", source, flags=re.MULTILINE)
    if re.search(r"^\s*(export|import)\b", body, flags=re.MULTILINE) or not names:
        raise RuntimeError("playthrough engine must only use `export function` declarations")
    return "const ArcPlaythrough=(function(){\n" + body.replace("</", "<\\/") + "\nreturn {" + ",".join(names) + "};\n})();"


def offline_html(data: dict[str, Any]) -> str:
    """Render a portable reader with an interactive, dependency-free SVG route map."""
    encoded = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(data["project"]["name"])
    exported_at = html.escape(data["exported_at"])
    template = """<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>__ARCADV_TITLE__｜劇情開發版</title>
  <style>
    *{box-sizing:border-box}
    :root{color-scheme:light;--blue:#176fe5;--ink:#172033;--muted:#657286;--line:#dbe3ec;--surface:#fff;--page:#f4f7fb}
    body{margin:0;font-family:system-ui,"Microsoft JhengHei",sans-serif;color:var(--ink);background:var(--page)}
    header{height:64px;background:#fff;border-bottom:1px solid var(--line);display:flex;align-items:center;padding:0 24px;gap:14px;position:sticky;top:0;z-index:3}
    header strong{font-size:18px;white-space:nowrap}header>span{color:var(--muted);font-size:12px;white-space:nowrap}
    .view-switch{display:flex;gap:4px;padding:3px;border:1px solid var(--line);background:#f7f9fc;border-radius:8px}
    .view-switch button,.map-toolbar button{border:0;background:transparent;color:#42516a;border-radius:5px;padding:7px 10px;cursor:pointer;font-weight:600}
    .view-switch button:hover,.map-toolbar button:hover{background:#eaf3ff;color:var(--blue)}
    .view-switch button.active{background:var(--blue);color:#fff}
    header input{margin-left:auto;width:260px;border:1px solid #d8e1eb;border-radius:7px;padding:9px 12px}
    main{display:grid;grid-template-columns:270px minmax(0,1fr);min-height:calc(100vh - 64px)}
    aside{background:#fff;border-right:1px solid var(--line);padding:16px;position:sticky;top:64px;height:calc(100vh - 64px);overflow:auto}
    aside h2{font-size:12px;margin:0 0 12px;color:#64748b}
    .map-link,.node-link{width:100%;text-align:left;border:0;background:none;padding:9px;border-radius:6px;cursor:pointer;font-size:12px;display:flex;gap:8px;align-items:center}
    .map-link{margin-bottom:8px;border:1px solid #d9e7fa;color:#175faa;font-weight:700;background:#f6faff}
    .map-link:hover,.map-link.active,.node-link:hover,.node-link.active{background:#eaf3ff;color:var(--blue)}
    .node-link b{width:50px;flex:none}.node-link span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    #content{padding:32px 5vw 80px;min-width:0}.node-content{max-width:1100px;margin:auto}
    .hero{display:grid;grid-template-columns:1fr minmax(260px,460px);gap:28px;align-items:start}
    .eyebrow{color:var(--blue);font-weight:700;font-size:12px}h1{font-size:30px;margin:9px 0}
    .summary{font-size:16px;line-height:1.75;color:#465266}.cover{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:10px;box-shadow:0 12px 35px #1a2e4a22}
    .annotated-cover{display:grid;place-items:center;width:100%;aspect-ratio:16/9;border-radius:10px;overflow:hidden;background:#0f1724;box-shadow:0 12px 35px #1a2e4a22}.annotation-image-plane{position:relative;overflow:hidden}.annotated-cover .cover{width:100%;height:100%;aspect-ratio:auto;border-radius:0;box-shadow:none}.export-annotation-svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.export-annotation-blur{position:absolute;background:#6b728044;backdrop-filter:blur(9px);-webkit-backdrop-filter:blur(9px);border:1px solid #ffffff73}
    .meta{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0}.meta span{background:#fff;border:1px solid var(--line);border-radius:5px;padding:7px 10px;font-size:11px}
    article{background:#fff;border:1px solid #dde5ed;border-radius:9px;margin-top:16px;padding:20px}article h2{font-size:14px;margin:0 0 12px}
    article p{white-space:pre-wrap;line-height:1.9;font-family:"PMingLiU",serif}.document-body{font-family:"PMingLiU",serif;line-height:1.9}
    .document-body img{display:block;max-width:100%;max-height:620px;margin:14px auto;border-radius:7px}.document-body figure{margin:16px 0}.document-body figcaption{text-align:center;color:#687386;font-size:12px}
    table{border-collapse:collapse;width:100%;font-size:11px}th,td{border:1px solid #dfe5ec;padding:8px;text-align:left}th{background:#f5f7fa}
    .map-page{max-width:none;margin:-12px -2.5vw 0}.map-heading{display:flex;justify-content:space-between;align-items:end;gap:20px;margin-bottom:16px}
    .map-heading h1{margin:0 0 4px}.map-heading p{margin:0;color:var(--muted);font-size:13px}.map-stats{display:flex;gap:8px}
    .map-stats span{background:#fff;border:1px solid var(--line);border-radius:7px;padding:7px 10px;color:#526075;font-size:11px;white-space:nowrap}
    .map-shell{background:#fff;border:1px solid var(--line);border-radius:11px;overflow:hidden;box-shadow:0 10px 35px #29425d12}
    .map-toolbar{height:48px;display:flex;align-items:center;gap:4px;padding:0 10px;border-bottom:1px solid var(--line);background:#fbfcfe}
    .map-toolbar span{margin-left:auto;color:#718096;font-size:11px}.map-toolbar button{border:1px solid #dce4ed;background:#fff;padding:6px 10px}
    .map-viewport{height:calc(100vh - 210px);min-height:480px;overflow:hidden;background-color:#fbfcfe;background-image:linear-gradient(#e9eef5 1px,transparent 1px),linear-gradient(90deg,#e9eef5 1px,transparent 1px);background-size:24px 24px}
    .map-viewport svg{display:block;width:100%;height:100%;cursor:grab;touch-action:none;user-select:none}.map-viewport svg.dragging{cursor:grabbing}
    .route-edge{fill:none;stroke:#8795a8;stroke-width:2}.route-edge.condition{stroke:#d38a13;stroke-dasharray:7 5}.route-edge.reference{stroke:#a3adbb;stroke-dasharray:3 5}.route-edge-label rect{fill:#fff;stroke:#d6dee8}.route-edge-label text{font-size:11px;fill:#526075;text-anchor:middle}
    .route-node{cursor:pointer;outline:none}.route-node .node-card{fill:#fff;stroke-width:2;filter:drop-shadow(0 5px 9px #243b5320)}
    .route-node:hover .node-card,.route-node:focus .node-card{stroke-width:3;filter:drop-shadow(0 8px 13px #176fe535)}
    .route-node .node-id{font-size:11px;font-weight:700}.route-node .node-title{font-size:14px;font-weight:700;fill:#172033}.route-node .node-summary{font-size:10px;fill:#657286}
    .route-node .node-status{font-size:9px;fill:#fff;text-anchor:middle;font-weight:700}.route-node .node-cover{clip-path:inset(0 round 5px)}
    .empty-map{display:grid;place-items:center;height:100%;color:#718096;text-align:center}
    .map-shell{position:relative}.map-toolbar .play-toggle{margin-left:6px;border-color:#176fe5;background:#176fe5;color:#fff;font-weight:700}.map-toolbar .play-toggle.active{background:#fff;color:#176fe5}
    .route-node,.route-edge,.route-edge-label{transition:opacity .25s}.route-node.play-dim,.route-edge-label.play-dim{opacity:.25}.route-edge.play-dim{opacity:.18}.route-node.play-visited{opacity:.9}
    .route-node.play-current .node-card{stroke:#176fe5;stroke-width:4;filter:drop-shadow(0 0 14px #176fe5aa)}
    .route-node.play-option .node-card{stroke:#e08a00;stroke-width:3.5;animation:playPulse 1.6s ease-in-out infinite}.route-node.play-option{cursor:pointer}
    @keyframes playPulse{50%{filter:drop-shadow(0 0 14px #e08a00bb)}}
    .route-edge.play-visited{stroke:#176fe5;stroke-width:4;stroke-dasharray:none}.route-edge.play-option{stroke:#e08a00;stroke-width:3;stroke-dasharray:9 6;animation:playDash 1s linear infinite}
    @keyframes playDash{to{stroke-dashoffset:-30}}
    @media(prefers-reduced-motion:reduce){.route-node.play-option .node-card,.route-edge.play-option{animation:none}}
    .play-panel{position:absolute;top:60px;right:12px;bottom:12px;width:310px;display:flex;flex-direction:column;gap:10px;overflow:auto;padding:12px 13px;border:1px solid #cfdcec;border-radius:10px;background:#fffffff5;box-shadow:0 14px 34px #182d4a2e;font-size:13px}
    .play-head{display:flex;align-items:center;justify-content:space-between}.play-badge{padding:3px 9px;border-radius:999px;background:#176fe5;color:#fff;font-size:11px;font-weight:700}
    .play-panel .play-close{border:0;background:none;font-size:18px;color:#64748b;padding:2px 6px}
    .play-start{display:grid;grid-template-columns:auto 1fr;gap:7px;align-items:center;color:#5d697b;font-size:11px;font-weight:700}.play-start select{min-width:0;padding:4px;border:1px solid #d9e1ea;border-radius:5px;font-size:11px}
    .play-current{padding:11px 12px;border:1px solid #c9dcf3;border-radius:8px;background:#f5f9ff}.play-current .eyebrow{font-size:11px}.play-current h3{margin:3px 0 5px;font-size:16px}
    .play-current p{margin:0 0 6px;color:#4a586c;font-size:12px;line-height:1.7;white-space:pre-wrap;max-height:11em;overflow:auto}.play-current small{display:block;color:#6b778a;font-size:11px}
    .play-current .play-read{margin-top:7px;border:0;background:none;padding:0;color:#176fe5;font-size:11px;font-weight:700;text-decoration:underline}
    .play-changes{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}.play-changes span{padding:2px 6px;border-radius:4px;background:#fff3d6;color:#6b4a00;font-size:11px}
    .play-choices{display:grid;gap:7px}.play-choices h4{margin:0;color:#5d697b;font-size:11px}
    .play-choices button{display:grid;grid-template-columns:22px 1fr;gap:8px;align-items:start;padding:9px 10px;border:1px solid #f0c77b;border-radius:8px;background:#fffaf0;text-align:left;cursor:pointer}
    .play-choices button:hover:not(:disabled){border-color:#e08a00;background:#fff3dc}.play-choices button:disabled{cursor:not-allowed;border-color:#e3e8ef;background:#f6f8fa;color:#8a95a4}
    .play-choices kbd{width:22px;height:22px;display:grid;place-items:center;border-radius:4px;background:#e08a00;color:#fff;font:700 11px/1 inherit}.play-choices button:disabled kbd{background:#b8c1cc}
    .play-choices strong{display:block;font-size:13px}.play-choices small{display:block;color:#6b778a;font-size:11px}.play-choices em{display:block;color:#b4232f;font-size:11px;font-style:normal}
    .play-end{padding:12px;border:1px solid #b8e0c4;border-radius:8px;background:#f2fbf5;color:#1f7a3f}.play-end strong{display:block}.play-end span{color:#4f6b58;font-size:11px}
    .play-actions{display:flex;align-items:center;gap:6px}.play-actions button{padding:5px 9px;border:1px solid #d9e1ea;border-radius:5px;background:#fff;font-size:11px;font-weight:700;cursor:pointer}.play-actions button:disabled{opacity:.45;cursor:not-allowed}
    .play-actions label{margin-left:auto;color:#6b778a;font-size:11px;display:flex;align-items:center;gap:4px}
    .play-tabs{display:flex;gap:4px;border-top:1px solid #e6ebf1;padding-top:8px}.play-tabs button{border:0;background:none;padding:3px 8px;border-radius:4px;color:#6b778a;font-size:11px;font-weight:700;cursor:pointer}.play-tabs button.active{background:#eaf3ff;color:#1559b5}
    .play-path{margin:0;padding-left:20px;font-size:12px;line-height:1.55;color:#4a586c}.play-path li.current{color:#1559b5;font-weight:700}.play-path em{display:block;color:#a06200;font-size:11px;font-style:normal}
    .play-flags{width:100%;border-collapse:collapse;font-size:12px}.play-flags th,.play-flags td{padding:4px 6px;border-bottom:1px solid #eef1f5;text-align:left}.play-flags tr.changed td{color:#a06200;font-weight:700}
    .play-hint{margin:0;color:#8a95a4;font-size:11px;line-height:1.6}
    .play-return{display:flex;align-items:center;gap:10px;margin-bottom:18px;padding:10px 14px;border:1px solid #c9dcf3;border-radius:8px;background:#f5f9ff;color:#1559b5;font-size:13px}.play-return button{border:1px solid #176fe5;background:#176fe5;color:#fff;border-radius:6px;padding:5px 10px;font-weight:700;cursor:pointer}
    @media(max-width:760px){.play-panel{top:auto;left:12px;width:auto;max-height:58%}}
    @media(max-width:900px){header>span{display:none}.map-page{margin:-12px -3vw 0}.map-heading{align-items:start}.map-stats{display:none}}
    @media(max-width:720px){header{height:auto;min-height:64px;flex-wrap:wrap;padding:10px 14px;gap:8px}header input{order:3;width:100%}main{grid-template-columns:1fr;min-height:calc(100vh - 104px)}aside{display:none}#content{padding:22px}.hero{grid-template-columns:1fr}.map-page{margin:0}.map-viewport{height:65vh;min-height:420px}.map-toolbar span{display:none}}
  </style>
</head>
<body>
  <header>
    <strong>__ARCADV_TITLE__</strong>
    <span>離線開發版｜匯出 __ARCADV_EXPORTED_AT__</span>
    <nav class="view-switch" aria-label="檢視模式">
      <button id="mapViewButton" type="button">路線圖</button>
      <button id="nodeViewButton" type="button">節點內容</button>
    </nav>
    <input id="search" placeholder="搜尋節點" aria-label="搜尋節點">
  </header>
  <main>
    <aside>
      <h2>專案節點</h2>
      <button class="map-link" id="mapLink" type="button"><span>⌘</span><span>劇情路線總覽</span></button>
      <div id="nav"></div>
    </aside>
    <section id="content"></section>
  </main>
  <script>
    __ARCADV_PLAYTHROUGH_ENGINE__
    window.__PROJECT_DATA__=__ARCADV_PROJECT_DATA__;
    const D=window.__PROJECT_DATA__;
    const nav=document.querySelector('#nav');
    const content=document.querySelector('#content');
    const search=document.querySelector('#search');
    const mapLink=document.querySelector('#mapLink');
    const mapViewButton=document.querySelector('#mapViewButton');
    const nodeViewButton=document.querySelector('#nodeViewButton');
    const SVG_NS='http://www.w3.org/2000/svg';
    const NODE_W=220;
    const NODE_H=132;
    const typeColors={normal:'#2774d8',condition:'#d18a0b',ending:'#d34747',item:'#8b5fc6',quest:'#6f56cf',note:'#718096',jump:'#327f98',random:'#bd5c9b',parallel:'#3b8f61',info:'#718096'};
    const statusLabels={draft:'草稿',in_progress:'進行中',review:'待確認',final:'已定稿'};
    const chapterOrder=new Map((D.chapters||[]).map(function(chapter,index){return [chapter.id,Number.isFinite(chapter.sort_order)?chapter.sort_order:index]}));
    const orderedNodes=[...(D.nodes||[])].sort(function(a,b){return (chapterOrder.get(a.chapter_id)||0)-(chapterOrder.get(b.chapter_id)||0)||String(a.readable_id).localeCompare(String(b.readable_id))});
    let mapState=null;

    function esc(value){
      return String(value==null?'':value).replace(/[&<>"']/g,function(character){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]});
    }
    function short(value,length){const text=String(value||'');return text.length>length?text.slice(0,length-1)+'…':text}
    function renderAnnotatedCover(node){
      if(!node.cover_url)return '';
      const items=Array.isArray(node.cover_annotations)?node.cover_annotations:[];
      if(!items.length)return '<img class="cover" src="'+esc(node.cover_url)+'" alt="'+esc(node.title)+'">';
      const imageRatio=Math.max(1,Number(node.cover_width)||16)/Math.max(1,Number(node.cover_height)||9);
      const frameRatio=16/9;
      const planeStyle=imageRatio>=frameRatio?'width:100%;height:'+(frameRatio/imageRatio*100)+'%':'height:100%;width:'+(imageRatio/frameRatio*100)+'%';
      const blur=items.filter(function(item){return item.type==='blur'}).map(function(item){return '<span class="export-annotation-blur" style="left:'+Number(item.x)*100+'%;top:'+Number(item.y)*100+'%;width:'+Number(item.width)*100+'%;height:'+Number(item.height)*100+'%"></span>'}).join('');
      const defs=items.map(function(item,index){return item.type==='arrow'?'<marker id="exportArrow'+index+'" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="'+esc(item.color)+'"/></marker>':''}).join('');
      const shapes=items.map(function(item,index){
        const x=Number(item.x)*100,y=Number(item.y)*100,color=esc(item.color||'#ef4444');
        if(item.type==='arrow')return '<line x1="'+x+'" y1="'+y+'" x2="'+Number(item.x2)*100+'" y2="'+Number(item.y2)*100+'" stroke="'+color+'" stroke-width="1.4" vector-effect="non-scaling-stroke" marker-end="url(#exportArrow'+index+')"/>';
        if(item.type==='rectangle')return '<rect x="'+x+'" y="'+y+'" width="'+Number(item.width)*100+'" height="'+Number(item.height)*100+'" rx="1" fill="none" stroke="'+color+'" stroke-width="1.4" vector-effect="non-scaling-stroke"/>';
        if(item.type==='number')return '<g transform="translate('+x+' '+y+')"><circle r="3.8" fill="'+color+'" stroke="#fff" stroke-width=".7"/><text y="1.7" text-anchor="middle" fill="#fff" font-size="5" font-weight="800">'+esc(item.number)+'</text></g>';
        if(item.type==='text')return '<text x="'+x+'" y="'+y+'" fill="'+color+'" stroke="#0009" stroke-width=".7" paint-order="stroke" font-size="5" font-weight="800">'+esc(item.text)+'</text>';
        return '';
      }).join('');
      return '<div class="annotated-cover"><div class="annotation-image-plane" style="'+planeStyle+'"><img class="cover" src="'+esc(node.cover_url)+'" alt="'+esc(node.title)+'">'+blur+'<svg class="export-annotation-svg" viewBox="0 0 100 100" preserveAspectRatio="none"><defs>'+defs+'</defs>'+shapes+'</svg></div></div>';
    }
    function goMap(){if(location.hash==='#/map')render();else location.hash='#/map'}
    function goNode(id){location.hash='#/node/'+encodeURIComponent(id)}
    function renderNav(query){
      const normalized=String(query||'').trim().toLowerCase();
      nav.innerHTML='';
      orderedNodes.filter(function(node){
        return (node.readable_id+' '+node.title+' '+node.summary+' '+node.location+' '+node.characters).toLowerCase().includes(normalized);
      }).forEach(function(node){
        const button=document.createElement('button');
        const id=document.createElement('b');
        const title=document.createElement('span');
        button.type='button';
        button.className='node-link';
        button.dataset.nodeId=node.id;
        id.textContent=node.readable_id;
        title.textContent=node.title;
        button.append(id,title);
        button.onclick=function(){goNode(node.id)};
        nav.appendChild(button);
      });
    }
    function svgElement(tag,attributes,text){
      const element=document.createElementNS(SVG_NS,tag);
      Object.entries(attributes||{}).forEach(function(entry){element.setAttribute(entry[0],String(entry[1]))});
      if(text!=null)element.textContent=text;
      return element;
    }
    function nodePositions(){
      const positions=new Map();
      orderedNodes.forEach(function(node,index){
        let x=Number(node.position_x);
        let y=Number(node.position_y);
        if(!Number.isFinite(x)||!Number.isFinite(y)){x=(index%4)*300;y=Math.floor(index/4)*210}
        positions.set(node.id,{x:x,y:y});
      });
      return positions;
    }
    function setMapView(){
      if(mapState)mapState.svg.setAttribute('viewBox',[mapState.x,mapState.y,mapState.width,mapState.height].join(' '));
    }
    function fitMap(){
      if(!mapState)return;
      mapState.x=mapState.bounds.x;
      mapState.y=mapState.bounds.y;
      mapState.width=mapState.bounds.width;
      mapState.height=mapState.bounds.height;
      setMapView();
    }
    function zoomMap(factor,anchorX,anchorY){
      if(!mapState)return;
      const nextWidth=Math.max(320,Math.min(mapState.bounds.width*2.5,mapState.width*factor));
      const ratio=nextWidth/mapState.width;
      const nextHeight=mapState.height*ratio;
      const centerX=anchorX==null?mapState.x+mapState.width/2:anchorX;
      const centerY=anchorY==null?mapState.y+mapState.height/2:anchorY;
      mapState.x=centerX-(centerX-mapState.x)*ratio;
      mapState.y=centerY-(centerY-mapState.y)*ratio;
      mapState.width=nextWidth;
      mapState.height=nextHeight;
      setMapView();
    }
    function renderRouteMap(){
      mapState=null;
      content.innerHTML='<div class="map-page"><div class="map-heading"><div><h1>劇情路線總覽</h1><p>拖曳空白處移動畫布、滾輪縮放；點擊節點即可閱讀完整內容。按「試玩路線」可從起點一路選擇分支。</p></div><div class="map-stats"><span>'+orderedNodes.length+' 個節點</span><span>'+(D.edges||[]).length+' 條連線</span><span>'+(D.chapters||[]).length+' 個章節</span></div></div><div class="map-shell"><div class="map-toolbar"><button type="button" data-action="zoom-in" title="放大">＋</button><button type="button" data-action="zoom-out" title="縮小">－</button><button type="button" data-action="fit">顯示全部</button><button type="button" class="play-toggle" data-action="play">▶ 試玩路線</button><span>所有內容均包含在此 HTML，無需網路連線</span></div><div class="map-viewport" id="mapViewport"></div></div></div>';
      const viewport=document.querySelector('#mapViewport');
      if(!orderedNodes.length){viewport.innerHTML='<div class="empty-map"><div><strong>目前沒有節點</strong><p>回到敘事工坊新增節點後再重新匯出。</p></div></div>';return}
      const positions=nodePositions();
      const xs=Array.from(positions.values()).map(function(position){return position.x});
      const ys=Array.from(positions.values()).map(function(position){return position.y});
      const padding=100;
      const bounds={x:Math.min.apply(null,xs)-padding,y:Math.min.apply(null,ys)-padding,width:Math.max(640,Math.max.apply(null,xs)-Math.min.apply(null,xs)+NODE_W+padding*2),height:Math.max(480,Math.max.apply(null,ys)-Math.min.apply(null,ys)+NODE_H+padding*2)};
      const svg=svgElement('svg',{role:'img','aria-label':'劇情節點路線圖',preserveAspectRatio:'xMidYMid meet'});
      const defs=svgElement('defs');
      const marker=svgElement('marker',{id:'routeArrow',markerWidth:8,markerHeight:8,refX:7,refY:4,orient:'auto',markerUnits:'strokeWidth'});
      marker.appendChild(svgElement('path',{d:'M 0 0 L 8 4 L 0 8 z',fill:'#8795a8'}));
      defs.appendChild(marker);
      svg.appendChild(defs);
      const edgeLayer=svgElement('g',{'aria-hidden':'true'});
      const nodeLayer=svgElement('g');
      svg.append(edgeLayer,nodeLayer);
      (D.edges||[]).forEach(function(edge){
        const source=positions.get(edge.source_node_id);
        const target=positions.get(edge.target_node_id);
        if(!source||!target)return;
        const sourceX=source.x+NODE_W;
        const sourceY=source.y+NODE_H/2;
        const targetX=target.x;
        const targetY=target.y+NODE_H/2;
        const bend=Math.max(75,Math.abs(targetX-sourceX)*0.45);
        edgeLayer.appendChild(svgElement('path',{'data-edge-id':edge.id,class:'route-edge '+(edge.edge_type==='condition'||edge.edge_type==='reference'?edge.edge_type:''),d:'M '+sourceX+' '+sourceY+' C '+(sourceX+bend)+' '+sourceY+', '+(targetX-bend)+' '+targetY+', '+targetX+' '+targetY,'marker-end':'url(#routeArrow)'}));
        const label=edge.label||edge.condition_expression;
        if(label){
          const centerX=(sourceX+targetX)/2;
          const centerY=(sourceY+targetY)/2-8;
          const width=Math.min(150,Math.max(42,String(label).length*12+16));
          const group=svgElement('g',{class:'route-edge-label','data-edge-id':edge.id});
          group.append(svgElement('rect',{x:centerX-width/2,y:centerY-13,width:width,height:22,rx:5}),svgElement('text',{x:centerX,y:centerY+2},short(label,11)));
          edgeLayer.appendChild(group);
        }
      });
      orderedNodes.forEach(function(node){
        const position=positions.get(node.id);
        const color=typeColors[node.node_type]||typeColors.normal;
        const group=svgElement('g',{class:'route-node','data-node-id':node.id,transform:'translate('+position.x+' '+position.y+')',tabindex:0,role:'button','aria-label':node.readable_id+' '+node.title});
        group.appendChild(svgElement('rect',{class:'node-card',x:0,y:0,width:NODE_W,height:NODE_H,rx:10,stroke:color}));
        group.appendChild(svgElement('circle',{cx:17,cy:18,r:6,fill:color}));
        group.appendChild(svgElement('text',{class:'node-id',x:29,y:22,fill:color},node.readable_id+' · '+node.type_label));
        if(node.cover_url)group.appendChild(svgElement('image',{class:'node-cover',href:node.cover_url,x:12,y:37,width:68,height:80,preserveAspectRatio:'xMidYMid slice'}));
        const textX=node.cover_url?92:14;
        group.appendChild(svgElement('text',{class:'node-title',x:textX,y:57},short(node.title,node.cover_url?14:23)));
        group.appendChild(svgElement('text',{class:'node-summary',x:textX,y:77},short(node.summary||'尚未填寫摘要',node.cover_url?18:30)));
        group.appendChild(svgElement('text',{class:'node-summary',x:textX,y:94},short(node.location||node.characters||'',node.cover_url?18:30)));
        const statusText=statusLabels[node.status]||node.status;
        const badgeWidth=Math.max(38,String(statusText).length*10+12);
        group.appendChild(svgElement('rect',{x:textX,y:104,width:badgeWidth,height:18,rx:9,fill:color}));
        group.appendChild(svgElement('text',{class:'node-status',x:textX+badgeWidth/2,y:117},statusText));
        group.onclick=function(event){event.stopPropagation();if(play){choosePlayTarget(node.id);return}goNode(node.id)};
        group.onkeydown=function(event){if(event.key==='Enter'||event.key===' '){event.preventDefault();goNode(node.id)}};
        nodeLayer.appendChild(group);
      });
      viewport.appendChild(svg);
      mapState={svg:svg,x:bounds.x,y:bounds.y,width:bounds.width,height:bounds.height,bounds:bounds,pointer:null};
      setMapView();
      svg.addEventListener('wheel',function(event){
        event.preventDefault();
        const rectangle=svg.getBoundingClientRect();
        const anchorX=mapState.x+(event.clientX-rectangle.left)/rectangle.width*mapState.width;
        const anchorY=mapState.y+(event.clientY-rectangle.top)/rectangle.height*mapState.height;
        zoomMap(event.deltaY<0?0.86:1.16,anchorX,anchorY);
      },{passive:false});
      svg.addEventListener('pointerdown',function(event){
        if(event.target.closest&&event.target.closest('.route-node'))return;
        svg.setPointerCapture(event.pointerId);
        svg.classList.add('dragging');
        mapState.pointer={id:event.pointerId,x:event.clientX,y:event.clientY,viewX:mapState.x,viewY:mapState.y};
      });
      svg.addEventListener('pointermove',function(event){
        if(!mapState.pointer||mapState.pointer.id!==event.pointerId)return;
        const rectangle=svg.getBoundingClientRect();
        mapState.x=mapState.pointer.viewX-(event.clientX-mapState.pointer.x)/rectangle.width*mapState.width;
        mapState.y=mapState.pointer.viewY-(event.clientY-mapState.pointer.y)/rectangle.height*mapState.height;
        setMapView();
      });
      function endPan(event){
        if(mapState&&mapState.pointer&&mapState.pointer.id===event.pointerId){mapState.pointer=null;svg.classList.remove('dragging')}
      }
      svg.addEventListener('pointerup',endPan);
      svg.addEventListener('pointercancel',endPan);
      document.querySelector('[data-action="zoom-in"]').onclick=function(){zoomMap(0.82)};
      document.querySelector('[data-action="zoom-out"]').onclick=function(){zoomMap(1.22)};
      document.querySelector('[data-action="fit"]').onclick=fitMap;
      document.querySelector('[data-action="play"]').onclick=function(){if(play)stopPlay();else startPlay()};
      if(play)updatePlay(false);
    }
    const playModel=ArcPlaythrough.buildPlaythroughModel(D);
    const nodeById=new Map((D.nodes||[]).map(function(node){return [node.id,node]}));
    let play=null;
    let viewAnimation=0;
    function playChoices(){return play?ArcPlaythrough.getChoices(playModel,play.session):[]}
    function startPlay(startId){
      const session=ArcPlaythrough.startPlaythrough(playModel,startId||ArcPlaythrough.defaultStartNodeId(playModel));
      if(!session)return;
      play={session:session,startId:session.nodeId,ignore:play?play.ignore:false,tab:play?play.tab:'path'};
      updatePlay(true);
    }
    function stopPlay(){
      play=null;
      const panel=document.querySelector('#playPanel');
      if(panel)panel.remove();
      applyPlayClasses();
      const toggle=document.querySelector('[data-action="play"]');
      if(toggle){toggle.classList.remove('active');toggle.textContent='▶ 試玩路線'}
      animateView(mapState?mapState.bounds:null);
    }
    function goStep(session){if(!session||!play)return;play.session=session;updatePlay(true)}
    function choosePlayEdge(edgeId){
      if(!play)return;
      const next=ArcPlaythrough.choose(playModel,play.session,edgeId,{ignoreConditions:play.ignore});
      if(next!==play.session)goStep(next);
    }
    function choosePlayTarget(nodeId){
      const choice=playChoices().find(function(item){return item.edge.target_node_id===nodeId&&(item.available||play.ignore)});
      if(choice)choosePlayEdge(choice.edge.id);
    }
    function applyPlayClasses(){
      const choices=playChoices().filter(function(choice){return choice.available||(play&&play.ignore)});
      const optionNodes=new Set(choices.map(function(choice){return choice.edge.target_node_id}));
      const optionEdges=new Set(choices.map(function(choice){return choice.edge.id}));
      const visitedNodes=new Set(play?play.session.path.map(function(step){return step.nodeId}):[]);
      const visitedEdges=new Set(play?play.session.path.map(function(step){return step.edgeId}).filter(Boolean):[]);
      document.querySelectorAll('.route-node').forEach(function(element){
        const id=element.getAttribute('data-node-id');
        element.classList.remove('play-current','play-option','play-visited','play-dim');
        if(!play)return;
        element.classList.add(id===play.session.nodeId?'play-current':optionNodes.has(id)?'play-option':visitedNodes.has(id)?'play-visited':'play-dim');
      });
      document.querySelectorAll('.route-edge,.route-edge-label').forEach(function(element){
        const id=element.getAttribute('data-edge-id');
        element.classList.remove('play-option','play-visited','play-dim');
        if(!play)return;
        element.classList.add(visitedEdges.has(id)?'play-visited':optionEdges.has(id)?'play-option':'play-dim');
      });
    }
    function animateView(target){
      if(!mapState||!target)return;
      cancelAnimationFrame(viewAnimation);
      const from={x:mapState.x,y:mapState.y,width:mapState.width,height:mapState.height};
      const started=performance.now();
      const reduce=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      function frame(now){
        const progress=reduce?1:Math.min(1,(now-started)/520);
        const eased=1-Math.pow(1-progress,3);
        ['x','y','width','height'].forEach(function(key){mapState[key]=from[key]+(target[key]-from[key])*eased});
        setMapView();
        if(progress<1)viewAnimation=requestAnimationFrame(frame);
      }
      viewAnimation=requestAnimationFrame(frame);
    }
    function playFocusBox(){
      const positions=nodePositions();
      const ids=[play.session.nodeId].concat(playChoices().map(function(choice){return choice.edge.target_node_id}));
      const boxes=ids.map(function(id){return positions.get(id)}).filter(Boolean);
      if(!boxes.length||!mapState)return null;
      let x=Math.min.apply(null,boxes.map(function(box){return box.x}));
      let y=Math.min.apply(null,boxes.map(function(box){return box.y}));
      let width=Math.max.apply(null,boxes.map(function(box){return box.x}))+NODE_W-x;
      let height=Math.max.apply(null,boxes.map(function(box){return box.y}))+NODE_H-y;
      const pad=90;
      x-=pad;y-=pad;width+=pad*2;height+=pad*2;
      if(width<760){x-=(760-width)/2;width=760}
      if(height<420){y-=(420-height)/2;height=420}
      const rectangle=mapState.svg.getBoundingClientRect();
      const reserve=rectangle.width>760?330:0;
      const usable=Math.max(200,rectangle.width-reserve);
      const scale=Math.max(width/usable,height/rectangle.height);
      const viewWidth=rectangle.width*scale;
      const viewHeight=rectangle.height*scale;
      return {x:x-(usable*scale-width)/2,y:y-(viewHeight-height)/2,width:viewWidth,height:viewHeight};
    }
    function formatFlag(value){return ArcPlaythrough.formatValue(value)}
    function renderPlayPanel(){
      const shell=document.querySelector('.map-shell');
      if(!shell||!play)return;
      let panel=document.querySelector('#playPanel');
      if(!panel){panel=document.createElement('aside');panel.id='playPanel';panel.className='play-panel';panel.setAttribute('aria-label','試玩模式');shell.appendChild(panel)}
      const session=play.session;
      const node=nodeById.get(session.nodeId)||{};
      const choices=playChoices();
      const ended=ArcPlaythrough.isRouteEnd(playModel,session);
      const variables=ArcPlaythrough.describeVariables(playModel,session);
      const startOptions=playModel.ordered.map(function(item){return '<option value="'+esc(item.id)+'"'+(item.id===play.startId?' selected':'')+'>'+esc(item.readable_id+'　'+item.title)+'</option>'}).join('');
      const changes=session.changes.length?'<div class="play-changes">'+session.changes.map(function(change){return '<span>'+esc(change.name)+'：'+esc(formatFlag(change.before))+' → <b>'+esc(formatFlag(change.after))+'</b></span>'}).join('')+'</div>':'';
      const meta=[node.characters?'登場：'+node.characters:'',node.location?'地點：'+node.location:'',node.time?'時間：'+node.time:''].filter(Boolean).join('　');
      const choiceHtml=ended?'<div class="play-end"><strong>'+(node.node_type==='ending'?'抵達結局':'這條路線沒有後續')+'</strong><span>共 '+session.path.length+' 個節點</span></div>':'<div class="play-choices"><h4>'+(choices.length>1?'選擇下一步':'下一步')+'</h4>'+choices.map(function(choice,index){
        const enabled=choice.available||play.ignore;
        const target=choice.target||{};
        const targetText=target.readable_id?target.readable_id+' '+target.title:'';
        return '<button type="button" data-choice="'+esc(choice.edge.id)+'"'+(enabled?'':' disabled')+'><kbd>'+(index+1)+'</kbd><span><strong>'+esc(choice.label)+'</strong>'+(targetText&&targetText!==choice.label?'<small>→ '+esc(targetText)+'</small>':'')+(choice.reason?'<em>'+esc(choice.reason)+'</em>':'')+'</span></button>';
      }).join('')+'</div>';
      const detail=play.tab==='flags'?(variables.length?'<table class="play-flags"><tbody>'+variables.map(function(variable){return '<tr class="'+(variable.value!==variable.initial?'changed':'')+'"><th>'+esc(variable.name)+'</th><td>'+esc(formatFlag(variable.value))+'</td></tr>'}).join('')+'</tbody></table>':'<p class="play-hint">此專案沒有定義變數。</p>'):'<ol class="play-path">'+session.path.map(function(step,index){const item=nodeById.get(step.nodeId)||{};return '<li class="'+(index===session.path.length-1?'current':'')+'">'+(step.label?'<em>'+esc(step.label)+(step.forced?'（忽略條件）':'')+'</em>':'')+'<b>'+esc(item.readable_id||'')+'</b> '+esc(item.title||'')+'</li>'}).join('')+'</ol>';
      panel.innerHTML='<div class="play-head"><span class="play-badge">▶ 試玩模式</span><button type="button" class="play-close" data-play="stop" aria-label="結束試玩" title="結束試玩（Esc）">×</button></div>'
        +'<label class="play-start">起點<select id="playStart" aria-label="試玩起點">'+startOptions+'</select></label>'
        +'<section class="play-current" aria-live="polite"><span class="eyebrow">'+esc((node.readable_id||'')+' · '+(node.type_label||'')+' · 第 '+session.path.length+' 步')+'</span><h3>'+esc(node.title||'')+'</h3>'+(node.summary?'<p>'+esc(node.summary)+'</p>':'')+(meta?'<small>'+esc(meta)+'</small>':'')+changes+'<button type="button" class="play-read" data-play="read">閱讀完整內容</button></section>'
        +choiceHtml
        +'<div class="play-actions"><button type="button" data-play="back"'+(session.previous?'':' disabled')+'>← 上一步</button><button type="button" data-play="restart">↺ 重新開始</button><label><input type="checkbox" id="playIgnore"'+(play.ignore?' checked':'')+'>忽略條件</label></div>'
        +'<div class="play-tabs" role="tablist"><button type="button" role="tab" data-tab="path" class="'+(play.tab==='path'?'active':'')+'">走過的路徑</button><button type="button" role="tab" data-tab="flags" class="'+(play.tab==='flags'?'active':'')+'">旗標狀態'+(variables.length?'（'+variables.length+'）':'')+'</button></div>'+detail
        +'<p class="play-hint">點路線圖上亮起的格子，或按數字鍵選擇；Backspace 上一步、Esc 結束。</p>';
      panel.querySelectorAll('[data-choice]').forEach(function(button){button.onclick=function(){choosePlayEdge(button.getAttribute('data-choice'))}});
      panel.querySelector('[data-play="stop"]').onclick=stopPlay;
      panel.querySelector('[data-play="back"]').onclick=function(){goStep(ArcPlaythrough.stepBack(play.session))};
      panel.querySelector('[data-play="restart"]').onclick=function(){startPlay(play.startId)};
      panel.querySelector('[data-play="read"]').onclick=function(){goNode(play.session.nodeId)};
      panel.querySelector('#playStart').onchange=function(event){startPlay(event.target.value)};
      panel.querySelector('#playIgnore').onchange=function(event){play.ignore=event.target.checked;updatePlay(false)};
      panel.querySelectorAll('[data-tab]').forEach(function(button){button.onclick=function(){play.tab=button.getAttribute('data-tab');renderPlayPanel()}});
    }
    function updatePlay(animate){
      if(!play||!mapState)return;
      const toggle=document.querySelector('[data-action="play"]');
      if(toggle){toggle.classList.add('active');toggle.textContent='■ 結束試玩'}
      applyPlayClasses();
      renderPlayPanel();
      const box=playFocusBox();
      if(box){if(animate)animateView(box);else{Object.assign(mapState,box);setMapView()}}
    }
    document.addEventListener('keydown',function(event){
      if(!play||!mapState||!document.querySelector('#playPanel'))return;
      const tag=event.target&&event.target.tagName;
      if(tag==='INPUT'||tag==='SELECT'||tag==='TEXTAREA'||event.ctrlKey||event.metaKey||event.altKey)return;
      const choices=playChoices();
      const number=Number(event.key);
      if(Number.isInteger(number)&&number>=1&&number<=choices.length){const choice=choices[number-1];if(choice.available||play.ignore){event.preventDefault();choosePlayEdge(choice.edge.id)}}
      else if(event.key==='Backspace'&&play.session.previous){event.preventDefault();goStep(ArcPlaythrough.stepBack(play.session))}
      else if(event.key==='Escape'){event.preventDefault();stopPlay()}
    });
    function renderNode(node){
      if(!node){content.innerHTML='<div class="node-content"><article><h2>找不到節點</h2><p>此節點可能已被刪除。</p></article></div>';return}
      const effects=node.variable_effects&&node.variable_effects.length?'<article><h2>流程與旗標變更</h2><table><thead><tr><th>時機</th><th>變數</th><th>操作</th><th>值</th></tr></thead><tbody>'+node.variable_effects.map(function(row){return '<tr><td>'+(row.timing==='enter'?'進入節點':'完成節點')+'</td><td>'+esc(row.variable_name)+'</td><td>'+esc(row.operation)+'</td><td>'+esc(row.value||'—')+'</td></tr>'}).join('')+'</tbody></table></article>':'';
      const scripts=node.scripts&&node.scripts.length?'<table><thead><tr><th>行</th><th>類型</th><th>角色</th><th>內容</th><th>背景</th><th>音效</th></tr></thead><tbody>'+node.scripts.map(function(row,index){return '<tr><td>'+(index+1)+'</td><td>'+esc(row.block_type)+'</td><td>'+esc(row.speaker)+'</td><td>'+esc(row.text)+'</td><td>'+esc(row.background)+'</td><td>'+esc(row.sound)+'</td></tr>'}).join('')+'</tbody></table>':'尚無開發腳本';
      const attachments=node.attachments&&node.attachments.length?'<article><h2>附件</h2>'+node.attachments.map(function(attachment){return '<p><a download="'+esc(attachment.name)+'" href="'+esc(attachment.data_url)+'">下載 '+esc(attachment.name)+'</a> · '+Math.ceil(attachment.size/1024)+' KB</p>'}).join('')+'</article>':'';
      const playBanner=play?'<div class="play-return"><span>試玩中：目前位於 '+esc((playModel.nodes.get(play.session.nodeId)||{}).readable_id||'')+'</span><button type="button" id="playReturn">返回路線圖繼續試玩</button></div>':'';
      content.innerHTML='<div class="node-content">'+playBanner+'<div class="hero"><div><span class="eyebrow">'+esc(node.readable_id)+' · '+esc(node.type_label)+'</span><h1>'+esc(node.title)+'</h1><p class="summary">'+esc(node.summary)+'</p><div class="meta"><span>狀態｜'+esc(statusLabels[node.status]||node.status)+'</span><span>地點｜'+esc(node.location||'未設定')+'</span><span>時間｜'+esc(node.time||'未設定')+'</span><span>人物｜'+esc(node.characters||'未設定')+'</span></div></div>'+renderAnnotatedCover(node)+'</div><article><h2>場景目的</h2><p>'+esc(node.purpose||'尚未填寫')+'</p></article>'+effects+'<article><h2>劇情正文</h2><div class="document-body">'+(node.document_html||'<p>尚未撰寫正文</p>')+'</div></article><article><h2>開發腳本</h2>'+scripts+'</article>'+attachments+'</div>';
      const playReturn=document.querySelector('#playReturn');
      if(playReturn)playReturn.onclick=goMap;
    }
    function render(){
      const route=location.hash||'#/map';
      const isMap=route==='#/map'||route==='#'||route==='';
      mapViewButton.classList.toggle('active',isMap);
      nodeViewButton.classList.toggle('active',!isMap);
      mapLink.classList.toggle('active',isMap);
      document.querySelectorAll('.node-link').forEach(function(element){element.classList.remove('active')});
      if(isMap){renderRouteMap();return}
      const id=decodeURIComponent(route.split('/').pop()||'');
      const node=D.nodes.find(function(item){return item.id===id})||D.nodes[0];
      document.querySelectorAll('.node-link').forEach(function(element){element.classList.toggle('active',Boolean(node)&&element.dataset.nodeId===node.id)});
      renderNode(node);
    }
    search.oninput=function(event){renderNav(event.target.value)};
    mapLink.onclick=goMap;
    mapViewButton.onclick=goMap;
    nodeViewButton.onclick=function(){if(orderedNodes.length)goNode(orderedNodes[0].id)};
    window.onhashchange=render;
    renderNav();
    if(!location.hash)location.hash='#/map';else render();
  </script>
</body>
</html>"""
    # The project data goes last so text inside it is never treated as a placeholder.
    return (
        template.replace("__ARCADV_PLAYTHROUGH_ENGINE__", playthrough_engine_script())
        .replace("__ARCADV_TITLE__", title).replace("__ARCADV_EXPORTED_AT__", exported_at)
        .replace("__ARCADV_PROJECT_DATA__", encoded)
    )


def printable_annotated_cover(node: dict[str, Any]) -> str:
    if not node.get("cover_url"):
        return ""
    cover_url = html.escape(str(node["cover_url"]), quote=True)
    title = html.escape(str(node.get("title", "")), quote=True)
    annotations = node.get("cover_annotations") if isinstance(node.get("cover_annotations"), list) else []
    if not annotations:
        return f'<img class="cover" src="{cover_url}" alt="{title}">'
    image_ratio = max(1, int(node.get("cover_width") or 16)) / max(1, int(node.get("cover_height") or 9))
    frame_ratio = 16 / 9
    plane_style = f'width:100%;height:{frame_ratio / image_ratio * 100:.4f}%' if image_ratio >= frame_ratio else f'height:100%;width:{image_ratio / frame_ratio * 100:.4f}%'

    blur_layers: list[str] = []
    definitions: list[str] = []
    shapes: list[str] = []
    for index, annotation in enumerate(annotations):
        kind = annotation.get("type")
        x = float(annotation.get("x", 0)) * 100
        y = float(annotation.get("y", 0)) * 100
        color = html.escape(str(annotation.get("color", "#ef4444")), quote=True)
        if kind == "blur":
            blur_layers.append(
                f'<span class="export-annotation-blur" style="left:{x:.4f}%;top:{y:.4f}%;'
                f'width:{float(annotation.get("width", 0)) * 100:.4f}%;height:{float(annotation.get("height", 0)) * 100:.4f}%"></span>'
            )
        elif kind == "arrow":
            marker_id = f"printArrow{index}"
            definitions.append(
                f'<marker id="{marker_id}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
                f'<path d="M0 0L10 5L0 10z" fill="{color}"/></marker>'
            )
            shapes.append(
                f'<line x1="{x:.4f}" y1="{y:.4f}" x2="{float(annotation.get("x2", x / 100)) * 100:.4f}" '
                f'y2="{float(annotation.get("y2", y / 100)) * 100:.4f}" stroke="{color}" stroke-width="1.4" '
                f'vector-effect="non-scaling-stroke" marker-end="url(#{marker_id})"/>'
            )
        elif kind == "rectangle":
            shapes.append(
                f'<rect x="{x:.4f}" y="{y:.4f}" width="{float(annotation.get("width", 0)) * 100:.4f}" '
                f'height="{float(annotation.get("height", 0)) * 100:.4f}" rx="1" fill="none" stroke="{color}" '
                f'stroke-width="1.4" vector-effect="non-scaling-stroke"/>'
            )
        elif kind == "number":
            number = html.escape(str(annotation.get("number", "")))
            shapes.append(
                f'<g transform="translate({x:.4f} {y:.4f})"><circle r="3.8" fill="{color}" stroke="#fff" stroke-width=".7"/>'
                f'<text y="1.7" text-anchor="middle" fill="#fff" font-size="5" font-weight="800">{number}</text></g>'
            )
        elif kind == "text":
            label = html.escape(str(annotation.get("text", "")))
            shapes.append(
                f'<text x="{x:.4f}" y="{y:.4f}" fill="{color}" stroke="#0009" stroke-width=".7" '
                f'paint-order="stroke" font-size="5" font-weight="800">{label}</text>'
            )
    return (
        f'<div class="annotated-cover"><div class="annotation-image-plane" style="{plane_style}"><img class="cover" src="{cover_url}" alt="{title}">'
        f'{"".join(blur_layers)}<svg class="export-annotation-svg" viewBox="0 0 100 100" preserveAspectRatio="none">'
        f'<defs>{"".join(definitions)}</defs>{"".join(shapes)}</svg></div></div>'
    )


def printable_html(data: dict[str, Any]) -> str:
    """Render the same export payload as a static, A4-friendly review document."""
    escape = lambda value: html.escape(str(value or ""))
    type_labels = NODE_TYPE_LABELS
    status_labels = {"draft": "草稿", "in_progress": "進行中", "review": "待確認", "final": "已定稿"}
    chapters = {item["id"]: item for item in data["chapters"]}
    nodes = sorted(data["nodes"], key=lambda item: (chapters.get(item["chapter_id"], {}).get("sort_order", 0), item.get("sort_order", 0)))
    node_by_id = {item["id"]: item for item in nodes}
    outgoing: dict[str, list[str]] = {}
    for edge in data["edges"]:
        target = node_by_id.get(edge["target_node_id"], {})
        label = edge.get("label") or edge.get("condition_expression") or "下一節點"
        outgoing.setdefault(edge["source_node_id"], []).append(f'{escape(label)} → {escape(target.get("readable_id", "?"))}')

    outline_rows = []
    for node in nodes:
        chapter = chapters.get(node["chapter_id"], {})
        outline_rows.append(
            f'<tr><td><b>{escape(node["readable_id"])}</b></td><td>{escape(chapter.get("title"))}</td>'
            f'<td>{escape(node["title"])}</td><td>{escape(type_labels.get(node["node_type"], node["node_type"]))}</td>'
            f'<td>{"<br>".join(outgoing.get(node["id"], ["—"]))}</td></tr>'
        )

    node_sections = []
    operation_labels = {"set": "設為", "add": "增加", "subtract": "減少", "toggle": "切換"}
    timing_labels = {"enter": "進入節點", "exit": "完成節點"}
    for node in nodes:
        chapter = chapters.get(node["chapter_id"], {})
        meta = [
            ("章節", chapter.get("title", "")), ("狀態", status_labels.get(node["status"], node["status"])),
            ("地點", node.get("location") or "未設定"), ("時間", node.get("time") or "未設定"),
            ("登場人物", node.get("characters") or "未設定"), ("條件", node.get("condition_expression") or "—"),
        ]
        meta_html = "".join(f'<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>' for label, value in meta)
        cover = printable_annotated_cover(node)
        document = node.get("document_html") or '<p class="empty">尚未撰寫正文</p>'
        scripts = node.get("scripts", [])
        if scripts:
            rows = []
            for index, row in enumerate(scripts, 1):
                performer = "／".join(value for value in (row.get("speaker", ""), row.get("expression", "")) if value)
                direction = "；".join(value for value in (row.get("command", ""), row.get("notes", "")) if value)
                rows.append(
                    f'<tr><td>{index}</td><td>{escape(row["block_type"])}</td><td>{escape(performer)}</td>'
                    f'<td>{escape(row["text"])}</td><td>{escape(row["background"])}</td><td>{escape(row["sound"])}</td>'
                    f'<td>{escape(direction)}</td></tr>'
                )
            script_html = f'<table class="scripts"><thead><tr><th>行</th><th>類型</th><th>角色／表情</th><th>內容</th><th>背景</th><th>音效</th><th>指令／備註</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
        else:
            script_html = '<p class="empty">尚無開發腳本</p>'
        effect_rows = "".join(
            f'<tr><td>{escape(timing_labels.get(effect["timing"], effect["timing"]))}</td>'
            f'<td>{escape(effect["variable_name"])}</td><td>{escape(operation_labels.get(effect["operation"], effect["operation"]))}</td>'
            f'<td>{escape(effect.get("value") or "—")}</td></tr>'
            for effect in node.get("variable_effects", [])
        )
        effects_html = f'<section class="content-block"><h2>流程與旗標變更</h2><table><thead><tr><th>時機</th><th>變數</th><th>操作</th><th>值</th></tr></thead><tbody>{effect_rows}</tbody></table></section>' if effect_rows else ""
        attachment_html = ""
        if node.get("attachments"):
            items = "".join(f'<li>{escape(item["name"])} · {max(1, (int(item["size"]) + 1023) // 1024)} KB</li>' for item in node["attachments"])
            attachment_html = f'<section class="content-block"><h2>附件</h2><ul>{items}</ul></section>'
        node_sections.append(f'''<article class="node-page">
          <div class="node-heading"><div><span>{escape(node["readable_id"])} · {escape(type_labels.get(node["node_type"], node["node_type"]))}</span><h1>{escape(node["title"])}</h1><p>{escape(node.get("summary") or "尚未填寫劇情摘要")}</p></div>{cover}</div>
          <dl class="meta-grid">{meta_html}</dl>
          <div class="design-grid"><section class="purpose"><h2>場景目的</h2><p>{escape(node.get("purpose") or "尚未填寫")}</p></section><section class="purpose"><h2>開發備註</h2><p>{escape(node.get("developer_notes") or "尚未填寫")}</p></section></div>
          {effects_html}
          <section class="content-block"><h2>劇情正文</h2><div class="document-body">{document}</div></section>
          <section class="content-block"><h2>開發腳本</h2>{script_html}</section>
          {attachment_html}
        </article>''')

    project_name = escape(data["project"]["name"])
    return f'''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>{project_name}｜劇情大綱</title><style>
@page{{size:A4;margin:15mm 13mm 17mm}}*{{box-sizing:border-box}}html{{print-color-adjust:exact;-webkit-print-color-adjust:exact}}body{{margin:0;color:#172033;font-family:"Microsoft JhengHei","Noto Sans TC",sans-serif;font-size:10.5pt;line-height:1.65}}.cover-page{{height:255mm;display:flex;flex-direction:column;justify-content:center;padding:16mm;border-top:5px solid #176fe5}}.cover-page .brand{{color:#176fe5;font-weight:700;letter-spacing:.14em}}.cover-page h1{{font-size:34pt;line-height:1.2;margin:10mm 0 4mm}}.cover-page p{{font-size:14pt;color:#596579}}.cover-page dl{{display:grid;grid-template-columns:repeat(3,1fr);gap:4mm;margin-top:24mm}}.cover-page dl div{{border-top:1px solid #cad5e2;padding-top:3mm}}dt{{color:#69768a;font-size:8.5pt}}dd{{margin:1mm 0 0;font-weight:600}}.outline{{break-before:page}}.outline>h1{{font-size:22pt;margin:0 0 5mm}}table{{width:100%;border-collapse:collapse;font-size:8.5pt}}th,td{{border:1px solid #d9e1ea;padding:2.2mm;vertical-align:top}}th{{background:#edf4fc;color:#24415f;text-align:left}}.node-page{{break-before:page}}.node-heading{{display:grid;grid-template-columns:1fr 58mm;gap:8mm;align-items:start;border-bottom:1px solid #d8e1ea;padding-bottom:6mm}}.node-heading>div>span{{color:#176fe5;font-size:9pt;font-weight:700;letter-spacing:.04em}}.node-heading h1{{font-size:24pt;line-height:1.2;margin:2mm 0 3mm}}.node-heading p{{margin:0;color:#526075;font-size:11pt}}.cover{{display:block;width:58mm;height:35mm;object-fit:cover;border-radius:2mm}}.annotated-cover{{display:grid;place-items:center;width:58mm;height:35mm;overflow:hidden;border-radius:2mm;background:#0f1724}}.annotation-image-plane{{position:relative;overflow:hidden}}.annotated-cover .cover{{width:100%;height:100%;border-radius:0}}.export-annotation-svg{{position:absolute;inset:0;width:100%;height:100%}}.export-annotation-blur{{position:absolute;background:#6b728044;backdrop-filter:blur(7px);-webkit-backdrop-filter:blur(7px);border:.2mm solid #ffffff73}}.meta-grid{{display:grid;grid-template-columns:repeat(3,1fr);margin:5mm 0;border:1px solid #dfe5ec;border-radius:2mm;overflow:hidden}}.meta-grid div{{padding:2.6mm 3mm;border-right:1px solid #e3e8ee;border-bottom:1px solid #e3e8ee}}.meta-grid div:nth-child(3n){{border-right:0}}.meta-grid div:nth-last-child(-n+3){{border-bottom:0}}.design-grid{{display:grid;grid-template-columns:1fr 1fr;gap:7mm}}.purpose,.content-block{{margin-top:5mm;break-inside:auto}}h2{{font-size:11pt;margin:0 0 2mm;padding-left:2.5mm;border-left:3px solid #176fe5}}p{{margin:0 0 2.5mm;white-space:pre-wrap}}.document-body{{font-family:"PMingLiU","Noto Serif TC",serif;font-size:11pt;line-height:1.9}}.document-body h1,.document-body h2,.document-body h3{{border:0;padding:0}}.document-body img{{display:block;max-width:100%;max-height:120mm;margin:4mm auto;border-radius:2mm}}.document-body table{{margin:3mm 0}}.scripts{{font-size:7.5pt;table-layout:fixed}}.scripts th:nth-child(1){{width:7mm}}.scripts th:nth-child(2){{width:13mm}}.scripts th:nth-child(3){{width:18mm}}.scripts th:nth-child(5),.scripts th:nth-child(6){{width:20mm}}.scripts th:nth-child(7){{width:26mm}}.scripts td{{overflow-wrap:anywhere}}.empty{{color:#8a95a4;font-style:italic}}a{{color:#176fe5}}blockquote{{margin:3mm 0;padding:2mm 4mm;border-left:3px solid #9bbce1;background:#f4f8fc}}ul,ol{{padding-left:6mm}}
</style></head><body><section class="cover-page"><span class="brand">敘事工坊 · STORY PLANNER</span><h1>{project_name}</h1><p>遊戲劇情大綱與開發腳本</p><dl><div><dt>匯出時間</dt><dd>{escape(data["exported_at"])}</dd></div><div><dt>章節</dt><dd>{len(data["chapters"])} 章</dd></div><div><dt>節點</dt><dd>{len(nodes)} 節點</dd></div></dl></section><section class="outline"><h1>劇情路線總覽</h1><table><thead><tr><th>節點</th><th>章節</th><th>標題</th><th>類型</th><th>下一節點</th></tr></thead><tbody>{"".join(outline_rows)}</tbody></table></section>{"".join(node_sections)}</body></html>'''


def chromium_executable_candidates() -> list[Path]:
    roots = [Path(os.environ.get(name, "")) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(name)]
    relative_paths = (
        Path("Microsoft/Edge/Application/msedge.exe"),
        Path("Google/Chrome/Application/chrome.exe"),
        Path("Chromium/Application/chrome.exe"),
    )
    return [root / relative for root in roots for relative in relative_paths if (root / relative).is_file()]


def render_pdf(content: str, destination: Path) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise HTTPException(503, "PDF renderer is not installed; reinstall backend requirements") from exc
    launch_errors: list[str] = []
    with sync_playwright() as playwright:
        browser = None
        for executable in chromium_executable_candidates():
            try:
                browser = playwright.chromium.launch(headless=True, executable_path=str(executable))
                break
            except Exception as exc:
                launch_errors.append(f"{executable.name}: {exc}")
        if browser is None:
            try:
                browser = playwright.chromium.launch(headless=True)
            except Exception as exc:
                launch_errors.append(str(exc))
                raise HTTPException(503, "No usable Chromium browser was found for PDF export") from exc
        try:
            page = browser.new_page()
            page.set_content(content, wait_until="load")
            page.wait_for_function("Array.from(document.images).every((image) => image.complete)")
            page.emulate_media(media="print")
            page.pdf(
                path=str(destination), format="A4", print_background=True, prefer_css_page_size=True,
                display_header_footer=True, header_template="<span></span>",
                footer_template='<div style="width:100%;font-size:8px;color:#748094;text-align:center"><span class="pageNumber"></span> / <span class="totalPages"></span></div>',
            )
        finally:
            browser.close()


@app.get("/api/projects/{project_id}/exports/html")
def export_html(project_id: str) -> FileResponse:
    with SessionLocal() as session:
        data = export_payload(session, project_id)
    path = EXPORTS / f"{data['project']['name']}_開發版.html"
    path.write_text(offline_html(data), encoding="utf-8")
    return FileResponse(path, media_type="text/html", filename=path.name)


@app.get("/api/projects/{project_id}/exports/pdf")
def export_pdf(project_id: str) -> FileResponse:
    with SessionLocal() as session:
        data = export_payload(session, project_id)
    path = EXPORTS / f"{data['project']['name']}_劇情大綱.pdf"
    render_pdf(printable_html(data), path)
    return FileResponse(path, media_type="application/pdf", filename=path.name)


def style_sheet(sheet) -> None:
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="315B85")
        cell.alignment = Alignment(vertical="center")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        letter = column[0].column_letter
        length = min(max(len(str(cell.value or "")) for cell in column) + 2, 45)
        sheet.column_dimensions[letter].width = max(length, 10)


def backup_settings() -> dict[str, Any]:
    settings = dict(DEFAULT_BACKUP_SETTINGS)
    if BACKUP_SETTINGS_FILE.is_file():
        try:
            saved = json.loads(BACKUP_SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                settings.update(saved)
        except (OSError, json.JSONDecodeError):
            pass
    settings["enabled"] = bool(settings.get("enabled", True))
    try:
        settings["interval_minutes"] = min(max(int(settings.get("interval_minutes", 10)), 5), 120)
    except (TypeError, ValueError):
        settings["interval_minutes"] = DEFAULT_BACKUP_SETTINGS["interval_minutes"]
    try:
        settings["retention_count"] = min(max(int(settings.get("retention_count", 20)), 3), 50)
    except (TypeError, ValueError):
        settings["retention_count"] = DEFAULT_BACKUP_SETTINGS["retention_count"]
    settings["backup_root"] = str(BACKUPS_ROOT)
    return settings


def write_backup_settings(payload: dict[str, Any]) -> dict[str, Any]:
    current = backup_settings()
    enabled = payload.get("enabled", current["enabled"])
    interval = payload.get("interval_minutes", current["interval_minutes"])
    retention = payload.get("retention_count", current["retention_count"])
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be a boolean")
    if isinstance(interval, bool) or not isinstance(interval, int) or not 5 <= interval <= 120:
        raise ValueError("Backup interval must be 5-120 minutes")
    if isinstance(retention, bool) or not isinstance(retention, int) or not 3 <= retention <= 50:
        raise ValueError("Backup retention must be 3-50 copies")
    saved = {"enabled": enabled, "interval_minutes": interval, "retention_count": retention}
    BACKUP_SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = BACKUP_SETTINGS_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(BACKUP_SETTINGS_FILE)
    return {**saved, "backup_root": str(BACKUPS_ROOT)}


def backup_project_directory(project_id: str) -> Path:
    project_key = re.sub(r"[^0-9A-Za-z._-]+", "-", project_id).strip("-.")[:80]
    if not project_key:
        project_key = hashlib.sha256(project_id.encode("utf-8")).hexdigest()[:16]
    path = BACKUPS_ROOT / project_key
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_source_signature(project_path: Path) -> str:
    digest = hashlib.sha256()
    excluded = {"exports"}
    for path in sorted(project_path.rglob("*"), key=lambda item: item.as_posix().casefold()):
        if not path.is_file() or any(part in excluded for part in path.relative_to(project_path).parts):
            continue
        if path.name in {"project.db-wal", "project.db-shm"} or path.suffix.lower() == ".storyzip":
            continue
        stat = path.stat()
        digest.update(path.relative_to(project_path).as_posix().encode("utf-8"))
        digest.update(str(stat.st_size).encode("ascii"))
        digest.update(str(stat.st_mtime_ns).encode("ascii"))
    return digest.hexdigest()


def backup_metadata(project_id: str) -> list[dict[str, Any]]:
    root = backup_project_directory(project_id)
    result: list[dict[str, Any]] = []
    for path in root.glob("*.json"):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            archive_path = root / str(item["filename"])
            if not archive_path.is_file() or item.get("project_id") != project_id:
                continue
            item["size"] = archive_path.stat().st_size
            item["download_url"] = f"/api/projects/{project_id}/backups/{item['id']}/download"
            result.append(item)
        except (OSError, json.JSONDecodeError, KeyError, TypeError):
            continue
    return sorted(result, key=lambda item: str(item.get("created_at", "")), reverse=True)


def extract_validated_backup(archive_path: Path, staging: Path, expected_project_id: str) -> None:
    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError("備份壓縮檔無法讀取") from exc
    with archive:
        total_size = 0
        for item in archive.infolist():
            member_path = Path(item.filename)
            unix_mode = item.external_attr >> 16
            total_size += item.file_size
            if (
                member_path.is_absolute()
                or bool(member_path.drive)
                or ".." in member_path.parts
                or item.filename.startswith(("/", "\\"))
                or unix_mode & 0o170000 == 0o120000
            ):
                raise ValueError("備份內含不安全的檔案路徑")
            if total_size > 4 * 1024 * 1024 * 1024:
                raise ValueError("備份解壓縮後容量異常過大")
        archive.extractall(staging)
    restored_manifest = manifest_data(staging)
    if restored_manifest.get("project_id") != expected_project_id:
        raise ValueError("備份屬於另一個專案")
    restored_db = staging / "project.db"
    integrity_error = database_integrity_error(restored_db)
    if integrity_error:
        raise ValueError(f"備份資料庫未通過完整性檢查：{integrity_error}")
    connection = sqlite3.connect(f"file:{restored_db.resolve().as_posix()}?mode=ro", uri=True, timeout=2)
    try:
        project_row = connection.execute("SELECT id FROM projects WHERE id = ? LIMIT 1", (expected_project_id,)).fetchone()
        if not project_row:
            raise ValueError("備份資料庫內找不到相符的專案資料")
    except sqlite3.Error as exc:
        raise ValueError(f"備份資料表無法驗證：{exc}") from exc
    finally:
        connection.close()


def backup_validation(project_id: str, archive_path: Path) -> tuple[bool, str]:
    try:
        stat = archive_path.stat()
    except OSError as exc:
        return False, str(exc)
    key = (str(archive_path.resolve()), stat.st_size, stat.st_mtime_ns, project_id)
    cached = BACKUP_VALIDATION_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        with tempfile.TemporaryDirectory(prefix="story-backup-check-") as temp_name:
            extract_validated_backup(archive_path, Path(temp_name), project_id)
        result = (True, "")
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
        result = (False, str(exc))
    BACKUP_VALIDATION_CACHE[key] = result
    return result


def validated_backup_metadata(project_id: str) -> list[dict[str, Any]]:
    result = []
    for item in backup_metadata(project_id):
        try:
            _, archive_path, _ = find_backup(project_id, str(item["id"]))
            valid, validation_error = backup_validation(project_id, archive_path)
        except (HTTPException, KeyError, OSError) as exc:
            valid, validation_error = False, str(exc)
        result.append({**item, "valid": valid, "validation_error": validation_error})
    return result


def find_backup(project_id: str, backup_id: str) -> tuple[dict[str, Any], Path, Path]:
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{8}", backup_id):
        raise HTTPException(404, "Backup not found")
    root = backup_project_directory(project_id).resolve()
    metadata_path = (root / f"{backup_id}.json").resolve()
    if metadata_path.parent != root or not metadata_path.is_file():
        raise HTTPException(404, "Backup not found")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        archive_path = (root / str(metadata["filename"])).resolve()
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise HTTPException(422, "Backup metadata is invalid") from exc
    if archive_path.parent != root or not archive_path.is_file() or metadata.get("project_id") != project_id:
        raise HTTPException(404, "Backup not found")
    return metadata, archive_path, metadata_path


def create_project_backup(project_id: str, reason: str, *, force: bool) -> dict[str, Any]:
    with BACKUP_LOCK:
        return build_project_backup(project_id, reason, force=force)


def build_project_backup(project_id: str, reason: str, *, force: bool) -> dict[str, Any]:
    if project_id != ACTIVE_PROJECT_ID:
        raise HTTPException(409, "Open the project before creating a backup")
    with SessionLocal() as session:
        project = session.get(Project, project_id)
        if not project:
            raise HTTPException(404, "Project not found")
        project_name = project.name
    signature = project_source_signature(PROJECT_DIR)
    existing = backup_metadata(project_id)
    if not force and existing and existing[0].get("source_signature") == signature:
        return {**existing[0], "created": False}
    if reason == "automatic" and not force and existing:
        try:
            newest = datetime.fromisoformat(str(existing[0]["created_at"]))
            elapsed_seconds = (datetime.now().astimezone() - newest).total_seconds()
            if elapsed_seconds < backup_settings()["interval_minutes"] * 60:
                return {**existing[0], "created": False}
        except (KeyError, TypeError, ValueError):
            pass

    root = backup_project_directory(project_id)
    now = datetime.now().astimezone()
    backup_id = f"{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"
    filename = f"{backup_id}.storyzip"
    archive_path = root / filename
    with tempfile.TemporaryDirectory(prefix="story-backup-") as temp_name:
        staging = Path(temp_name) / f"{project_name}.storyproject"
        shutil.copytree(PROJECT_DIR, staging, ignore=shutil.ignore_patterns("exports", "*.storyzip", "project.db", "project.db-wal", "project.db-shm"))
        source_db = sqlite3.connect(DB_PATH)
        target_db = sqlite3.connect(staging / "project.db")
        try:
            source_db.backup(target_db)
        finally:
            target_db.close()
            source_db.close()
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in staging.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(staging).as_posix())

    metadata = {
        "id": backup_id,
        "project_id": project_id,
        "project_name": project_name,
        "created_at": now.isoformat(),
        "reason": reason if reason in {"automatic", "manual", "pre_restore", "pre_import", "pre_agent"} else "manual",
        "filename": filename,
        "source_signature": signature,
        "size": archive_path.stat().st_size,
        "download_url": f"/api/projects/{project_id}/backups/{backup_id}/download",
        "created": True,
    }
    metadata_path = root / f"{backup_id}.json"
    temporary = metadata_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(metadata_path)

    retention = backup_settings()["retention_count"]
    for stale in backup_metadata(project_id)[retention:]:
        try:
            _, stale_archive, stale_metadata = find_backup(project_id, stale["id"])
            stale_archive.unlink(missing_ok=True)
            stale_metadata.unlink(missing_ok=True)
        except (OSError, HTTPException):
            continue
    return metadata


@app.get("/api/backup-settings")
def get_backup_settings() -> dict[str, Any]:
    return backup_settings()


@app.put("/api/backup-settings")
def put_backup_settings(payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return write_backup_settings(payload)
    except (OSError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/projects/{project_id}/backups")
def list_project_backups(project_id: str) -> list[dict[str, Any]]:
    return backup_metadata(project_id)


@app.post("/api/projects/{project_id}/backups")
def post_project_backup(project_id: str, reason: str = "manual", force: bool = True) -> dict[str, Any]:
    return create_project_backup(project_id, reason, force=force)


@app.get("/api/projects/{project_id}/backups/{backup_id}/download")
def download_project_backup(project_id: str, backup_id: str) -> FileResponse:
    metadata, archive_path, _ = find_backup(project_id, backup_id)
    project_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", str(metadata.get("project_name", "project")))
    return FileResponse(archive_path, media_type="application/zip", filename=f"{project_name}_{backup_id}.storyzip")


@app.delete("/api/projects/{project_id}/backups/{backup_id}")
def delete_project_backup(project_id: str, backup_id: str) -> dict[str, bool]:
    _, archive_path, metadata_path = find_backup(project_id, backup_id)
    archive_path.unlink()
    metadata_path.unlink()
    return {"ok": True}


@app.post("/api/projects/{project_id}/backups/{backup_id}/restore")
def restore_project_backup(project_id: str, backup_id: str) -> dict[str, Any]:
    with BACKUP_LOCK:
        return perform_project_backup_restore(project_id, backup_id)


def perform_project_backup_restore(project_id: str, backup_id: str) -> dict[str, Any]:
    if project_id != ACTIVE_PROJECT_ID:
        raise HTTPException(409, "Open the project before restoring a backup")
    _, archive_path, _ = find_backup(project_id, backup_id)
    safe_restore = PROJECT_SAFE_MODE is not None
    safety_backup = None if safe_restore else build_project_backup(project_id, "pre_restore", force=True)
    current_path = PROJECT_DIR.resolve()
    parent = current_path.parent
    staging = Path(tempfile.mkdtemp(prefix=".arcadvtools-restore-new-", dir=parent))
    if safe_restore:
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        rollback = parent / f"{current_path.name}.corrupt-{stamp}-{uuid.uuid4().hex[:6]}"
    else:
        rollback = parent / f".arcadvtools-restore-old-{uuid.uuid4().hex}"
    try:
        extract_validated_backup(archive_path, staging, project_id)

        if engine is not None:
            engine.dispose()
        os.replace(current_path, rollback)
        try:
            os.replace(staging, current_path)
            configure_project(current_path)
        except Exception as restore_error:
            failed_restore = None
            if current_path.exists():
                failed_restore = parent / f".arcadvtools-restore-failed-{uuid.uuid4().hex}"
                os.replace(current_path, failed_restore)
            if rollback.exists():
                os.replace(rollback, current_path)
            if safe_restore:
                enter_project_safe_mode(current_path, str((PROJECT_SAFE_MODE or {}).get("error", restore_error)))
            else:
                configure_project(current_path)
            raise
        if not safe_restore:
            shutil.rmtree(rollback, ignore_errors=True)
    except Exception as exc:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise HTTPException(422, f"無法還原備份：{exc}") from exc
    return {
        "ok": True,
        "restored_backup_id": backup_id,
        "safety_backup_id": safety_backup["id"] if safety_backup else "",
        "preserved_path": str(rollback) if safe_restore else "",
    }


@app.get("/api/projects/{project_id}/backup")
def backup_project(project_id: str) -> FileResponse:
    metadata = create_project_backup(project_id, "manual", force=True)
    _, archive_path, _ = find_backup(project_id, metadata["id"])
    return FileResponse(archive_path, media_type="application/zip", filename=f"{metadata['project_name']}_{metadata['id']}.storyzip")


@app.post("/api/projects/restore")
async def restore_project(file: UploadFile = File(...)) -> dict[str, Any]:
    if not (file.filename or "").lower().endswith(".storyzip"):
        raise HTTPException(400, "Only .storyzip backups are accepted")
    data = await file.read()
    if len(data) > 2 * 1024 * 1024 * 1024:
        raise HTTPException(413, "Backup exceeds 2 GB")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise HTTPException(400, "Invalid backup archive") from exc
    members = archive.infolist()
    names = {item.filename for item in members}
    if "manifest.json" not in names or "project.db" not in names:
        raise HTTPException(400, "Backup is missing manifest.json or project.db")
    for item in members:
        member_path = Path(item.filename)
        if member_path.is_absolute() or ".." in member_path.parts:
            raise HTTPException(400, "Unsafe path in backup")
    base_name = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "-", Path(file.filename or "restored").stem).strip("-_") or "restored"
    destination = RESTORED_PROJECTS / f"{base_name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    destination.mkdir(parents=True, exist_ok=False)
    archive.extractall(destination)
    archive.close()
    try:
        manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    except Exception as exc:
        shutil.rmtree(destination)
        raise HTTPException(400, "Invalid manifest.json") from exc
    return {"ok": True, "project_name": manifest.get("name", base_name), "restored_path": str(destination)}


def spreadsheet_publish_tables(session: Session, project_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data = graph_data(session, project_id)
    node_by_id = {node["id"]: node for node in data["nodes"]}
    chapter_by_id = {chapter["id"]: chapter for chapter in data["chapters"]}
    outline = [["節點 ID", "章節", "標題", "類型", "摘要", "封面網址", "前置", "出口", "狀態"]]
    for node in data["nodes"]:
        previous = "、".join(node_by_id.get(edge["source_node_id"], {}).get("readable_id", "?") for edge in data["edges"] if edge["target_node_id"] == node["id"])
        following = "、".join(node_by_id.get(edge["target_node_id"], {}).get("readable_id", "?") for edge in data["edges"] if edge["source_node_id"] == node["id"])
        outline.append([
            node["readable_id"], chapter_by_id.get(node["chapter_id"], {}).get("title", ""), node["title"],
            NODE_TYPE_LABELS.get(node["node_type"], node["node_type"]), node["summary"], node.get("cover_url", ""), previous, following, node["status"],
        ])

    scripts = [["節點 ID", "行號", "類型", "角色", "表情", "內容", "背景", "音效", "演出／備註"]]
    script_rows = list(session.scalars(select(ScriptBlock).where(ScriptBlock.node_id.in_(list(node_by_id))).order_by(ScriptBlock.node_id, ScriptBlock.sort_order))) if node_by_id else []
    for block in script_rows:
        scripts.append([
            node_by_id.get(block.node_id, {}).get("readable_id", "?"), block.sort_order, block.block_type,
            block.speaker, block.expression, block.text, block.background, block.sound, "；".join(value for value in (block.command, block.notes) if value),
        ])

    choices = [["來源節點", "標籤／選項", "條件", "跳轉目標", "連線類型"]]
    for edge in data["edges"]:
        choices.append([
            node_by_id.get(edge["source_node_id"], {}).get("readable_id", "?"), edge["label"], edge["condition_expression"],
            node_by_id.get(edge["target_node_id"], {}).get("readable_id", "?"), edge["edge_type"],
        ])

    variables = [["名稱", "型別", "初始值", "設定位置", "使用位置", "說明"]]
    operation_labels = {"set": "設為", "add": "增加", "subtract": "減少", "toggle": "切換"}
    timing_labels = {"enter": "進入", "exit": "完成"}
    for variable in data["variables"]:
        settings = []
        for effect in data["variable_effects"]:
            if effect["variable_id"] != variable["id"]:
                continue
            node = node_by_id.get(effect["node_id"], {})
            value = f" {effect['value']}" if effect.get("value") else ""
            settings.append(f"{node.get('readable_id', '?')}（{timing_labels.get(effect['timing'], effect['timing'])}：{operation_labels.get(effect['operation'], effect['operation'])}{value}）")
        usages = []
        token = re.compile(rf"(?<![A-Za-z0-9_\u4e00-\u9fff]){re.escape(variable['name'])}(?![A-Za-z0-9_\u4e00-\u9fff])")
        for node in data["nodes"]:
            if token.search(node.get("condition_expression", "")):
                usages.append(node["readable_id"])
        for edge in data["edges"]:
            if token.search(edge.get("condition_expression", "")):
                usages.append(f"{node_by_id.get(edge['source_node_id'], {}).get('readable_id', '?')} 連線")
        variables.append([
            variable["name"], variable["data_type"], variable["initial_value"], "、".join(settings) or "—",
            "、".join(dict.fromkeys(usages)) or "—", variable["description"],
        ])

    assets = [["素材 ID", "類型", "名稱", "節點／使用位置", "狀態", "相對路徑"]]
    asset_rows = list(session.scalars(select(Asset).where(Asset.project_id == project_id).order_by(Asset.name)))
    for asset in asset_rows:
        usages = list(session.scalars(select(AssetUsage).where(AssetUsage.asset_id == asset.id)))
        assets.append([asset.id, asset.kind, asset.name, "、".join(item.entity_id for item in usages), asset.status, asset.relative_path])

    revisions = [
        ["專案", "版本", "匯出時間", "資料格式"],
        [data["project"]["name"], APP_VERSION, datetime.now().isoformat(timespec="minutes"), f"storyproject schema {SCHEMA_REVISION.split('_', 1)[0].lstrip('0') or '0'}"],
    ]
    metadata = [["實體", "可讀編號／名稱", "UUID"]]
    metadata.extend(["章節", chapter["title"], chapter["id"]] for chapter in data["chapters"])
    metadata.extend(["節點", node["readable_id"], node["id"]] for node in data["nodes"])
    metadata.extend(["連線", edge.get("label") or edge["edge_type"], edge["id"]] for edge in data["edges"])
    metadata.extend(["腳本", f"{node_by_id.get(block.node_id, {}).get('readable_id', '?')} #{block.sort_order}", block.id] for block in script_rows)
    metadata.extend(["變數", variable["name"], variable["id"]] for variable in data["variables"])
    metadata.extend(["素材", asset.name, asset.id] for asset in asset_rows)
    tables = [
        {"title": "01_劇情大綱", "values": outline},
        {"title": "02_完整腳本", "values": scripts},
        {"title": "03_選項與分支", "values": choices},
        {"title": "04_變數與旗標", "values": variables},
        {"title": "05_素材需求", "values": assets},
        {"title": "06_修改資訊", "values": revisions},
        {"title": GOOGLE_METADATA_SHEET, "values": metadata, "hidden": True},
    ]
    return data, tables


GOOGLE_MANUAL_SHEET = "99_人工備註"
GOOGLE_METADATA_SHEET = "07_ArcADVtools資料"
LEGACY_GOOGLE_METADATA_SHEET = "07_ArcNote資料"


def google_sheets_http_error(exc: GoogleSheetsError) -> HTTPException:
    return HTTPException(exc.status_code, exc.message)


def google_publish_state_file(project_id: str) -> Path:
    if project_id != ACTIVE_PROJECT_ID:
        raise HTTPException(409, "請先開啟要發佈的專案。")
    return PROJECT_DIR / "publish" / "google-sheets.json"


def google_table_preview(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "title": table["title"],
            "row_count": max(len(table["values"]) - 1, 0),
            "column_count": max((len(row) for row in table["values"]), default=0),
            "hidden": bool(table.get("hidden")),
        }
        for table in tables
    ]


@app.get("/api/projects/{project_id}/publishes/google-sheets/status")
def google_sheets_status(project_id: str) -> dict[str, Any]:
    connection_error = ""
    try:
        client = load_oauth_client(GOOGLE_OAUTH_CLIENT_FILE)
    except GoogleSheetsError as exc:
        raise google_sheets_http_error(exc) from exc
    try:
        token_payload, refresh_token = load_google_token(GOOGLE_OAUTH_TOKEN_FILE)
    except GoogleSheetsError as exc:
        token_payload, refresh_token = {}, ""
        connection_error = exc.message
    with SessionLocal() as session:
        _, tables = spreadsheet_publish_tables(session, project_id)
    published = load_json(google_publish_state_file(project_id))
    return {
        "configured": bool(client),
        "connected": bool(client and refresh_token),
        "account_email": str(token_payload.get("email", "")),
        "secure_storage": token_payload.get("storage") == "windows-dpapi",
        "connection_error": connection_error,
        "spreadsheet": published or None,
        "tables": google_table_preview(tables),
        "manual_sheet": GOOGLE_MANUAL_SHEET,
    }


@app.post("/api/google-sheets/oauth-client")
async def upload_google_oauth_client(file: UploadFile = File(...)) -> dict[str, Any]:
    if not (file.filename or "").lower().endswith(".json"):
        raise HTTPException(400, "請選擇 Google Cloud 下載的 OAuth JSON 檔案。")
    content = await file.read()
    if len(content) > 64 * 1024:
        raise HTTPException(413, "OAuth JSON 檔案異常過大。")
    try:
        value = json.loads(content.decode("utf-8-sig"))
        previous = load_oauth_client(GOOGLE_OAUTH_CLIENT_FILE)
        client = save_oauth_client(GOOGLE_OAUTH_CLIENT_FILE, value)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, "OAuth JSON 格式無法辨識。") from exc
    except GoogleSheetsError as exc:
        raise google_sheets_http_error(exc) from exc
    if previous.get("client_id") and previous.get("client_id") != client["client_id"]:
        GOOGLE_OAUTH_TOKEN_FILE.unlink(missing_ok=True)
    return {"ok": True, "client_id_hint": f"…{client['client_id'][-28:]}"}


@app.post("/api/google-sheets/oauth/start")
def start_google_oauth(request: Request) -> dict[str, str]:
    client = load_oauth_client(GOOGLE_OAUTH_CLIENT_FILE)
    if not client:
        raise HTTPException(409, "請先匯入 Google Cloud 的電腦版 OAuth JSON。")
    verifier, challenge = pkce_pair()
    state = uuid.uuid4().hex
    redirect_uri = f"{str(request.base_url).rstrip('/')}/api/google-sheets/oauth/callback"
    now = datetime.now(timezone.utc)
    with GOOGLE_OAUTH_LOCK:
        expired = [key for key, item in GOOGLE_OAUTH_STATES.items() if item["expires_at"] <= now]
        for key in expired:
            GOOGLE_OAUTH_STATES.pop(key, None)
        GOOGLE_OAUTH_STATES[state] = {
            "verifier": verifier,
            "redirect_uri": redirect_uri,
            "expires_at": now + timedelta(minutes=10),
        }
    return {"authorization_url": authorization_url(client, redirect_uri, state, challenge)}


def google_oauth_callback_page(ok: bool, message: str) -> HTMLResponse:
    event = json.dumps({"type": "arcadvtools-google-oauth", "ok": ok, "message": message}, ensure_ascii=False)
    title = "Google Sheets 已連結" if ok else "Google Sheets 連結失敗"
    tone = "#198754" if ok else "#c2414b"
    body = f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>{html.escape(title)}</title>
<body style="font-family:system-ui,sans-serif;background:#f4f7fb;color:#18324c;display:grid;place-items:center;min-height:100vh;margin:0">
<main style="background:white;border:1px solid #dce4ec;border-radius:16px;padding:32px;max-width:420px;box-shadow:0 20px 50px #2343">
<h1 style="font-size:21px;margin:0 0 12px;color:{tone}">{html.escape(title)}</h1><p style="line-height:1.65;margin:0">{html.escape(message)}</p>
<p style="color:#6c7b8d;font-size:13px">這個視窗可以關閉了。</p></main>
<script>if(window.opener)window.opener.postMessage({event},window.location.origin);</script></body></html>"""
    return HTMLResponse(body, status_code=200 if ok else 400)


@app.get("/api/google-sheets/oauth/callback")
def finish_google_oauth(state: str = "", code: str = "", error: str = "") -> HTMLResponse:
    with GOOGLE_OAUTH_LOCK:
        pending = GOOGLE_OAUTH_STATES.pop(state, None)
    if error:
        return google_oauth_callback_page(False, "Google 未授權 ArcADVtools 存取試算表。")
    if not pending or pending["expires_at"] <= datetime.now(timezone.utc):
        return google_oauth_callback_page(False, "授權要求已過期，請回到 ArcADVtools 重新連結。")
    if not code:
        return google_oauth_callback_page(False, "Google 沒有回傳授權碼。")
    try:
        client = load_oauth_client(GOOGLE_OAUTH_CLIENT_FILE)
        token = exchange_authorization_code(client, code, pending["redirect_uri"], pending["verifier"])
        save_google_token(GOOGLE_OAUTH_TOKEN_FILE, token)
    except GoogleSheetsError as exc:
        return google_oauth_callback_page(False, exc.message)
    return google_oauth_callback_page(True, "帳戶已連結，可以回到 ArcADVtools 發佈。")


@app.delete("/api/google-sheets/connection")
def disconnect_google_sheets() -> dict[str, bool]:
    try:
        _, refresh_token = load_google_token(GOOGLE_OAUTH_TOKEN_FILE)
        if refresh_token:
            revoke_token(refresh_token)
    except GoogleSheetsError:
        pass
    GOOGLE_OAUTH_TOKEN_FILE.unlink(missing_ok=True)
    return {"ok": True}


def google_sheet_properties(metadata: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("properties", {}).get("title", "")): item.get("properties", {})
        for item in metadata.get("sheets", [])
        if item.get("properties", {}).get("title")
    }


def google_header_color() -> dict[str, float]:
    return {"red": 49 / 255, "green": 91 / 255, "blue": 133 / 255}


def google_format_requests(tables: list[dict[str, Any]], properties: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    for table in tables:
        sheet_id = properties[table["title"]]["sheetId"]
        columns = max((len(row) for row in table["values"]), default=1)
        rows = max(len(table["values"]), 1)
        requests.extend([
            {"updateSheetProperties": {
                "properties": {"sheetId": sheet_id, "gridProperties": {"frozenRowCount": 1}, "hidden": bool(table.get("hidden"))},
                "fields": "gridProperties.frozenRowCount,hidden",
            }},
            {"repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": columns},
                "cell": {"userEnteredFormat": {
                    "backgroundColor": google_header_color(),
                    "textFormat": {"foregroundColor": {"red": 1, "green": 1, "blue": 1}, "bold": True},
                    "verticalAlignment": "MIDDLE", "wrapStrategy": "WRAP",
                }},
                "fields": "userEnteredFormat(backgroundColor,textFormat,verticalAlignment,wrapStrategy)",
            }},
            {"autoResizeDimensions": {"dimensions": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": 0, "endIndex": columns}}},
            {"setBasicFilter": {"filter": {"range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": rows, "startColumnIndex": 0, "endColumnIndex": columns}}}},
        ])
    return requests


@app.post("/api/projects/{project_id}/publishes/google-sheets")
def publish_to_google_sheets(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        client = load_oauth_client(GOOGLE_OAUTH_CLIENT_FILE)
        _, refresh_token = load_google_token(GOOGLE_OAUTH_TOKEN_FILE)
        if not client or not refresh_token:
            raise GoogleSheetsError(409, "請先連結 Google 帳戶。")
        access_token = refresh_access_token(client, refresh_token)
        state_file = google_publish_state_file(project_id)
        previous = load_json(state_file)
        mode = str(payload.get("mode", "create_new"))
        if mode not in {"create_new", "update_existing"}:
            raise GoogleSheetsError(400, "未知的 Google Sheets 發佈模式。")
        with SessionLocal() as session:
            data, tables = spreadsheet_publish_tables(session, project_id)

        created = mode == "create_new"
        if created:
            sheet_specs = [
                {"properties": {"title": table["title"], "hidden": bool(table.get("hidden"))}}
                for table in tables
            ]
            sheet_specs.append({"properties": {"title": GOOGLE_MANUAL_SHEET}})
            created_sheet = sheets_api_request("POST", "/spreadsheets", access_token, payload={
                "properties": {"title": f"{data['project']['name']}｜ArcADVtools 開發資料"},
                "sheets": sheet_specs,
            })
            spreadsheet_id = normalize_spreadsheet_id(str(created_sheet.get("spreadsheetId", "")))
        else:
            raw_id = str(payload.get("spreadsheet_id") or previous.get("spreadsheet_id") or "")
            spreadsheet_id = normalize_spreadsheet_id(raw_id)

        metadata = sheets_api_request("GET", f"/spreadsheets/{spreadsheet_id}", access_token, params={"fields": "spreadsheetId,spreadsheetUrl,properties.title,sheets.properties"})
        properties = google_sheet_properties(metadata)
        legacy = properties.get(LEGACY_GOOGLE_METADATA_SHEET)
        if legacy is not None and GOOGLE_METADATA_SHEET not in properties:
            # Spreadsheets published before the rename keep their metadata sheet under the new name.
            sheets_api_request("POST", f"/spreadsheets/{spreadsheet_id}:batchUpdate", access_token, payload={
                "requests": [{"updateSheetProperties": {"properties": {"sheetId": legacy.get("sheetId"), "title": GOOGLE_METADATA_SHEET}, "fields": "title"}}]
            })
            properties[GOOGLE_METADATA_SHEET] = {**properties.pop(LEGACY_GOOGLE_METADATA_SHEET), "title": GOOGLE_METADATA_SHEET}
        missing = [table["title"] for table in tables if table["title"] not in properties]
        manual_missing = GOOGLE_MANUAL_SHEET not in properties
        manual_needs_initial_values = created or manual_missing
        if manual_missing:
            missing.append(GOOGLE_MANUAL_SHEET)
        if missing:
            sheets_api_request("POST", f"/spreadsheets/{spreadsheet_id}:batchUpdate", access_token, payload={
                "requests": [{"addSheet": {"properties": {"title": title, "hidden": title == GOOGLE_METADATA_SHEET}}} for title in missing]
            })
            metadata = sheets_api_request("GET", f"/spreadsheets/{spreadsheet_id}", access_token, params={"fields": "spreadsheetId,spreadsheetUrl,properties.title,sheets.properties"})
            properties = google_sheet_properties(metadata)

        clear_ranges = []
        value_data = []
        for table in tables:
            columns = max((len(row) for row in table["values"]), default=1)
            clear_ranges.append(f"'{table['title']}'!A:{get_column_letter(columns)}")
            value_data.append({"range": f"'{table['title']}'!A1", "majorDimension": "ROWS", "values": table["values"]})
        sheets_api_request("POST", f"/spreadsheets/{spreadsheet_id}/values:batchClear", access_token, payload={"ranges": clear_ranges})
        if manual_needs_initial_values:
            value_data.append({
                "range": f"'{GOOGLE_MANUAL_SHEET}'!A1",
                "majorDimension": "ROWS",
                "values": [["節點 ID／主題", "人工備註"], ["（這張工作表由團隊自由使用）", "ArcADVtools 後續發佈不會清除或覆寫這裡。"]],
            })
        sheets_api_request("POST", f"/spreadsheets/{spreadsheet_id}/values:batchUpdate", access_token, payload={
            "valueInputOption": "RAW", "includeValuesInResponse": False, "data": value_data,
        })
        sheets_api_request("POST", f"/spreadsheets/{spreadsheet_id}:batchUpdate", access_token, payload={
            "requests": google_format_requests(tables, properties),
        })

        published_at = datetime.now().astimezone().isoformat(timespec="seconds")
        canonical = json.dumps(tables, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        result = {
            "project_name": data["project"]["name"],
            "spreadsheet_id": spreadsheet_id,
            "spreadsheet_url": str(metadata.get("spreadsheetUrl") or f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"),
            "spreadsheet_title": str(metadata.get("properties", {}).get("title") or f"{data['project']['name']}｜ArcADVtools 開發資料"),
            "created": created,
            "published_at": published_at,
            "revision": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            "sheet_count": len(tables),
            "row_count": sum(max(len(table["values"]) - 1, 0) for table in tables),
        }
        atomic_json_write(state_file, result)
        return result
    except GoogleSheetsError as exc:
        raise google_sheets_http_error(exc) from exc


@app.get("/api/projects/{project_id}/exports/xlsx")
def export_xlsx(project_id: str) -> FileResponse:
    with SessionLocal() as session:
        data, tables = spreadsheet_publish_tables(session, project_id)
        workbook = Workbook()
        workbook.remove(workbook.active)
        for table in tables:
            sheet = workbook.create_sheet(table["title"])
            for row in table["values"]:
                sheet.append(row)
            sheet.sheet_state = "hidden" if table.get("hidden") else "visible"
            style_sheet(sheet)
        path = EXPORTS / f"{data['project']['name']}_開發資料.xlsx"
        workbook.save(path)
    return FileResponse(path, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=path.name)


# ---------------------------------------------------------------------------
# AI agent connection (Model Context Protocol)
# ---------------------------------------------------------------------------

MCP_MODES = {"off", "read", "write"}
MCP_LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
AGENT_EVENTS_LOCK = threading.Lock()
AGENT_EVENTS: list[dict[str, Any]] = []
AGENT_EVENT_SEQUENCE = 0
MCP = McpServer(sys.modules[__name__])


def mcp_settings() -> dict[str, Any]:
    saved = load_json(MCP_SETTINGS_FILE) if MCP_SETTINGS_FILE.is_file() else {}
    mode = str(saved.get("mode") or "off")
    return {"mode": mode if mode in MCP_MODES else "off"}


def record_agent_event(kind: str, summary: str, result: dict[str, Any]) -> dict[str, Any]:
    """Remember an agent change so the open editor can refresh, focus the new nodes and offer undo."""
    global AGENT_EVENT_SEQUENCE
    with AGENT_EVENTS_LOCK:
        AGENT_EVENT_SEQUENCE += 1
        event = {
            "seq": AGENT_EVENT_SEQUENCE, "kind": kind, "summary": summary, "project_id": ACTIVE_PROJECT_ID,
            "node_ids": list(result.get("node_ids", [])), "chapter_ids": list(result.get("chapter_ids", [])),
            "backup_id": result.get("backup_id"), "created_at": now_iso(),
        }
        AGENT_EVENTS.append(event)
        del AGENT_EVENTS[:-50]
        return event


def mcp_connection_info(request: Request) -> dict[str, Any]:
    server = request.scope.get("server") or ("127.0.0.1", 8000)
    port = server[1] if isinstance(server, (tuple, list)) and len(server) > 1 else 8000
    if getattr(sys, "frozen", False):
        command, args, cwd = str(Path(sys.executable).with_name("ArcADVtools-mcp.exe")), [], ""
    else:
        command, args, cwd = sys.executable, ["-m", "backend.mcp_stdio"], str(BUNDLE_ROOT)
    return {
        **mcp_settings(), "http_url": f"http://127.0.0.1:{port}/mcp", "stdio_command": command, "stdio_args": args,
        "stdio_cwd": cwd, "stdio_env": {} if port == 47653 else {"ARCADVTOOLS_MCP_URL": f"http://127.0.0.1:{port}/mcp"},
    }


@app.get("/api/mcp/settings")
def get_mcp_settings(request: Request) -> dict[str, Any]:
    return mcp_connection_info(request)


@app.put("/api/mcp/settings")
def put_mcp_settings(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    mode = str(payload.get("mode") or "")
    if mode not in MCP_MODES:
        raise HTTPException(400, "mode must be off, read or write")
    atomic_json_write(MCP_SETTINGS_FILE, {"mode": mode})
    return mcp_connection_info(request)


@app.get("/api/projects/{project_id}/agent-events")
def get_agent_events(project_id: str, since: int = -1) -> dict[str, Any]:
    with AGENT_EVENTS_LOCK:
        latest = AGENT_EVENT_SEQUENCE
        events = [] if since < 0 else [event for event in AGENT_EVENTS if event["seq"] > since and event["project_id"] == project_id]
    return {"latest": latest, "events": events}


def mcp_request_is_local(request: Request) -> bool:
    """Reject DNS-rebinding and cross-site requests: only loopback hosts and loopback (or absent) origins."""
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    if host not in MCP_LOCAL_HOSTS:
        return False
    origin = request.headers.get("origin")
    if origin is None:
        return True
    match = re.match(r"^https?://([^/:]+|\[[^\]]+\])(:\d+)?$", origin.strip().lower())
    return bool(match and match.group(1) in MCP_LOCAL_HOSTS)


@app.post("/mcp")
async def mcp_endpoint(request: Request) -> Any:
    if not mcp_request_is_local(request):
        return JSONResponse(status_code=403, content={"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": "Only local connections are allowed"}})
    try:
        message = await request.json()
    except ValueError:
        return JSONResponse(status_code=400, content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
    mode = mcp_settings()["mode"]
    if isinstance(message, list):
        responses = [response for item in message if (response := await run_in_threadpool(MCP.handle, item, mode)) is not None]
        return JSONResponse(responses) if responses else Response(status_code=202)
    response = await run_in_threadpool(MCP.handle, message, mode)
    return JSONResponse(response) if response is not None else Response(status_code=202)


@app.get("/mcp")
def mcp_stream_not_offered() -> Response:
    # This server answers every request directly and never pushes messages, so no SSE stream is offered.
    return Response(status_code=405, headers={"Allow": "POST"})


@app.delete("/mcp")
def mcp_session_end() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})


# ---------------------------------------------------------------------------
# Agent edits to existing route maps
# ---------------------------------------------------------------------------

def node_content_stats(session: Session, project_id: str) -> dict[str, dict[str, int]]:
    node_ids = select(StoryNode.id).join(Chapter, Chapter.id == StoryNode.chapter_id).where(Chapter.project_id == project_id)
    stats: dict[str, dict[str, int]] = {}
    for node_id, text in session.execute(select(NodeDocument.node_id, NodeDocument.plain_text).where(NodeDocument.node_id.in_(node_ids))):
        stats.setdefault(node_id, {})["document_chars"] = len(re.sub(r"\s", "", text or ""))
    for node_id, count in session.execute(select(ScriptBlock.node_id, func.count()).where(ScriptBlock.node_id.in_(node_ids)).group_by(ScriptBlock.node_id)):
        stats.setdefault(node_id, {})["scripts"] = int(count)
    for node_id, count in session.execute(select(Attachment.node_id, func.count()).where(Attachment.node_id.in_(node_ids)).group_by(Attachment.node_id)):
        stats.setdefault(node_id, {})["attachments"] = int(count)
    return stats


def route_fingerprint(graph: dict[str, Any]) -> str:
    """Hash of everything an agent edit depends on, to refuse applying a preview to a changed project."""
    relevant = {key: graph.get(key) for key in ("chapters", "nodes", "edges", "variables", "variable_effects")}
    return hashlib.sha256(json.dumps(relevant, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def preview_agent_changes(project_id: str, changes: Any) -> dict[str, Any]:
    with SessionLocal() as session:
        graph = graph_data(session, project_id)
        content = node_content_stats(session, project_id)
    try:
        plan = plan_changes(graph, changes, content)
    except ChangeError as exc:
        raise HTTPException(400, str(exc)) from exc
    before = {issue["message"] for issue in project_issues(graph)}
    after = project_issues(plan.graph)
    readable = {node["id"]: node["readable_id"] for node in plan.graph["nodes"]}
    def show(issue: dict[str, str]) -> dict[str, str]:
        message = issue["message"]
        for node_id, label in readable.items():
            if node_id.startswith("new:"):
                message = message.replace(label, f"新節點 {label[4:]}")
        return {"code": issue["code"], "severity": issue["severity"], "message": message}
    return {
        "operations": plan.operations, "fingerprint": route_fingerprint(graph),
        "changes": plan.descriptions, "warnings": plan.warnings,
        "new_issues": [show(issue) for issue in after if issue["message"] not in before][:60],
        "resolved_issues": sorted(before - {issue["message"] for issue in after})[:60],
    }


def apply_agent_changes(project_id: str, operations: list[dict[str, Any]], fingerprint: str) -> dict[str, Any]:
    """Replay validated agent operations in one transaction after a pre-agent backup."""
    with SessionLocal() as session:
        if route_fingerprint(graph_data(session, project_id)) != fingerprint:
            raise HTTPException(409, "專案在預覽之後已被修改，請重新呼叫 preview_changes。")
    backup = create_project_backup(project_id, "pre_agent", force=True)
    created: list[str] = []
    updated: set[str] = set()
    deleted: list[str] = []
    edge_changes = 0
    with SessionLocal.begin() as session:
        ids: dict[str, str] = {}
        counters = next_readable_ids(list(session.scalars(
            select(StoryNode.readable_id).join(Chapter, Chapter.id == StoryNode.chapter_id).where(Chapter.project_id == project_id)
        )))

        def real(identifier: str) -> str:
            return ids.get(identifier, identifier)

        def existing_node(identifier: str) -> StoryNode:
            node = session.get(StoryNode, real(identifier))
            if not node:
                raise HTTPException(409, "預覽中的節點已不存在，請重新呼叫 preview_changes。")
            return node

        for operation in operations:
            kind = operation["op"]
            if kind == "add_variable":
                item = operation["variable"]
                variable = Variable(id=f"var-{uuid.uuid4()}", project_id=project_id, name=item["name"], data_type=item["data_type"],
                                    initial_value=item["initial_value"], description=item["description"])
                session.add(variable)
                ids[item["id"]] = variable.id
            elif kind == "add_node":
                values = operation["node"]
                prefix = NODE_TYPE_PREFIXES[values["node_type"]]
                counters[prefix] = counters.get(prefix, 0) + 1
                node = StoryNode(
                    id=f"node-{uuid.uuid4()}", chapter_id=values["chapter_id"], readable_id=f"{prefix}{counters[prefix]:03d}",
                    node_type=values["node_type"], title=values["title"], summary=values["summary"], purpose=values["purpose"],
                    status=values["status"], position_x=values["position_x"], position_y=values["position_y"], location_id=None,
                    location="", time=values["time"], characters="", developer_notes=values["developer_notes"], cover_url="",
                    condition_expression=values["condition_expression"],
                )
                session.add(node)
                session.flush()
                apply_node_resource_links(session, node, {"characters": "、".join(values["character_names"]), "location": values["location"]})
                ids[operation["id"]] = node.id
                created.append(node.id)
            elif kind == "update_node":
                node = existing_node(operation["id"])
                if node.id not in updated and node.id not in created:
                    record_node_revision(session, node.id, "AI 代理修改前")
                links: dict[str, Any] = {}
                for column, value in operation["updates"].items():
                    if column == "character_names":
                        links["characters"] = "、".join(value)
                    elif column == "location":
                        links["location"] = value
                    else:
                        setattr(node, column, value)
                if links:
                    session.flush()
                    apply_node_resource_links(session, node, links)
                updated.add(node.id)
            elif kind == "delete_node":
                node = existing_node(operation["id"])
                deleted.append(f"{node.readable_id} {node.title}")
                updated.discard(node.id)
                if node.id in created:
                    created.remove(node.id)
                session.flush()
                remove_node_rows(session, node.id)
                session.flush()
            elif kind == "add_edge":
                edge = StoryEdge(id=f"edge-{uuid.uuid4()}", source_node_id=real(operation["source"]), target_node_id=real(operation["target"]),
                                 label=operation["label"], edge_type=operation["edge_type"], condition_expression=operation["condition_expression"])
                session.add(edge)
                ids[operation["id"]] = edge.id
                edge_changes += 1
            elif kind == "update_edge":
                edge = session.get(StoryEdge, real(operation["id"]))
                if not edge:
                    raise HTTPException(409, "預覽中的連線已不存在，請重新呼叫 preview_changes。")
                for column, value in operation["updates"].items():
                    setattr(edge, column, real(value) if column == "target_node_id" else value)
                edge_changes += 1
            elif kind == "delete_edge":
                edge = session.get(StoryEdge, real(operation["id"]))
                if edge:
                    session.delete(edge)
                edge_changes += 1
            elif kind == "set_effects":
                node = existing_node(operation["id"])
                if node.id not in updated and node.id not in created:
                    record_node_revision(session, node.id, "AI 代理修改前")
                for effect in session.scalars(select(VariableEffect).where(VariableEffect.node_id == node.id)):
                    session.delete(effect)
                session.flush()
                for effect in operation["effects"]:
                    session.add(VariableEffect(id=f"effect-{uuid.uuid4()}", node_id=node.id, variable_id=real(effect["variable_id"]),
                                               sort_order=effect["sort_order"], operation=effect["operation"], value=effect["value"], timing=effect["timing"]))
                updated.add(node.id)
            session.flush()
        for node_id in created:
            record_node_revision(session, node_id, "由 AI 代理建立")
        for node_id in updated - set(created):
            if session.get(StoryNode, node_id):
                record_node_revision(session, node_id, "由 AI 代理修改", force=True)
        project = session.get(Project, project_id)
        if project:
            project.updated_at = now_iso()
    return {
        "created_node_ids": created, "updated_node_ids": sorted(updated - set(created)), "deleted_nodes": deleted,
        "edge_changes": edge_changes, "backup_id": backup.get("id"),
    }


# ---------------------------------------------------------------------------
# Route verification with the shared playthrough engine (run under Node.js)
# ---------------------------------------------------------------------------

PLAYTHROUGH_RUNNER_PATH = BUNDLE_ROOT / "backend" / "app" / "playthrough_runner.mjs"


def node_runtime() -> str | None:
    """Prefer the Node.js that ships with Playwright (also inside the installer), then a system Node."""
    override = (os.environ.get("ARCADVTOOLS_NODE") or os.environ.get("ARCNOTE_NODE", "")).strip()
    if override and Path(override).is_file():
        return override
    try:
        from playwright._impl._driver import compute_driver_executable

        found = compute_driver_executable()
        candidate = Path(found[0] if isinstance(found, (tuple, list)) else found)
        if candidate.is_file():
            return str(candidate)
    except Exception:
        pass
    return shutil.which("node")


def run_playthrough(project_id: str, task: dict[str, Any]) -> dict[str, Any]:
    node = node_runtime()
    if not node:
        raise HTTPException(503, "找不到 Node.js 執行環境，無法執行路線驗證。請重新安裝敘事工坊，或安裝 Node.js。")
    with SessionLocal() as session:
        graph = graph_data(session, project_id)
    payload = json.dumps({"graph": graph, "task": task}, ensure_ascii=False, default=str)
    try:
        completed = subprocess.run(
            [node, str(PLAYTHROUGH_RUNNER_PATH)], input=payload.encode("utf-8"), capture_output=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, "路線驗證超過 60 秒，請縮小範圍（指定起點或降低 max_states）。") from exc
    try:
        output = json.loads(completed.stdout.decode("utf-8") or "{}")
    except ValueError as exc:
        raise HTTPException(500, f"路線驗證失敗：{completed.stderr.decode('utf-8', errors='replace')[:400]}") from exc
    if not output.get("ok"):
        raise HTTPException(400, str(output.get("error") or "路線驗證失敗"))
    return output["result"]

