from __future__ import annotations

import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_ROOT = ROOT / "backend" / "migrations"
SCHEMA_REVISION = "0005_node_resource_links"
SCHEMA_VERSION = 5
REQUIRED_TABLES = {
    "projects", "chapters", "story_nodes", "story_edges", "node_documents", "script_blocks",
    "variables", "characters", "locations", "assets", "asset_usages", "attachments",
}
FINAL_REQUIRED_TABLES = REQUIRED_TABLES | {"variable_effects", "node_revisions", "node_characters"}


def migration_config(database_path: Path) -> Config:
    config = Config(str(ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_ROOT))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path.resolve().as_posix()}")
    return config


def database_revision(database_path: Path) -> str | None:
    if not database_path.is_file():
        return None
    engine = create_engine(f"sqlite:///{database_path.resolve().as_posix()}")
    try:
        tables = set(inspect(engine).get_table_names())
        if "alembic_version" not in tables:
            return None
        with engine.connect() as connection:
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    finally:
        engine.dispose()


def migrate_database(database_path: Path) -> str:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{database_path.resolve().as_posix()}")
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    config = migration_config(database_path)
    existing_revision = database_revision(database_path)
    if tables and existing_revision is None:
        missing = REQUIRED_TABLES - tables
        if missing:
            raise RuntimeError(f"Existing database has an incomplete schema; missing tables: {', '.join(sorted(missing))}")
        if "node_revisions" in tables:
            engine = create_engine(f"sqlite:///{database_path.resolve().as_posix()}")
            try:
                asset_columns = {column["name"] for column in inspect(engine).get_columns("assets")}
            finally:
                engine.dispose()
            command.stamp(config, "0004_asset_annotations" if "annotation_json" in asset_columns else "0003_node_revisions", purge=True)
            command.upgrade(config, "head")
        else:
            legacy_revision = "0002_variable_effects" if "variable_effects" in tables else "0001_initial"
            command.stamp(config, legacy_revision, purge=True)
            command.upgrade(config, "head")
    else:
        command.upgrade(config, "head")
    revision = database_revision(database_path)
    if revision != SCHEMA_REVISION:
        raise RuntimeError(f"Database migration stopped at {revision or 'unknown'}; expected {SCHEMA_REVISION}")
    engine = create_engine(f"sqlite:///{database_path.resolve().as_posix()}")
    try:
        missing = FINAL_REQUIRED_TABLES - set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    if missing:
        raise RuntimeError(f"Database migration is incomplete; missing tables: {', '.join(sorted(missing))}")
    return revision


def update_manifest_schema(project_directory: Path, revision: str) -> None:
    path = project_directory / "manifest.json"
    if not path.is_file():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") == SCHEMA_VERSION and data.get("schema_revision") == revision:
        return
    data["schema_version"] = SCHEMA_VERSION
    data["schema_revision"] = revision
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
