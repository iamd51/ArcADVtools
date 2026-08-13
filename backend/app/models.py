from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String, default="zh-TW")
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso)


class Chapter(Base):
    __tablename__ = "chapters"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String, default="draft")


class StoryNode(Base):
    __tablename__ = "story_nodes"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    chapter_id: Mapped[str] = mapped_column(ForeignKey("chapters.id"), index=True)
    readable_id: Mapped[str] = mapped_column(String, index=True)
    node_type: Mapped[str] = mapped_column(String, default="scene")
    title: Mapped[str] = mapped_column(String, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    purpose: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String, default="draft")
    position_x: Mapped[int] = mapped_column(Integer, default=0)
    position_y: Mapped[int] = mapped_column(Integer, default=0)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id", ondelete="RESTRICT"), index=True, nullable=True)
    location: Mapped[str] = mapped_column(String, default="")
    time: Mapped[str] = mapped_column(String, default="")
    characters: Mapped[str] = mapped_column(String, default="")
    developer_notes: Mapped[str] = mapped_column(Text, default="")
    cover_url: Mapped[str] = mapped_column(Text, default="")
    condition_expression: Mapped[str] = mapped_column(Text, default="")


class StoryEdge(Base):
    __tablename__ = "story_edges"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    source_node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), index=True)
    target_node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String, default="")
    edge_type: Mapped[str] = mapped_column(String, default="normal")
    condition_expression: Mapped[str] = mapped_column(Text, default="")


class NodeDocument(Base):
    __tablename__ = "node_documents"
    node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), primary_key=True)
    tiptap_json: Mapped[str] = mapped_column(Text, default='{"type":"doc","content":[]}')
    plain_text: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[str] = mapped_column(String, default=now_iso)


class ScriptBlock(Base):
    __tablename__ = "script_blocks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    block_type: Mapped[str] = mapped_column(String, default="TALK")
    speaker: Mapped[str] = mapped_column(String, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    expression: Mapped[str] = mapped_column(String, default="")
    command: Mapped[str] = mapped_column(Text, default="")
    background: Mapped[str] = mapped_column(String, default="")
    sound: Mapped[str] = mapped_column(String, default="")
    notes: Mapped[str] = mapped_column(Text, default="")


class Variable(Base):
    __tablename__ = "variables"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String, index=True)
    data_type: Mapped[str] = mapped_column(String, default="boolean")
    initial_value: Mapped[str] = mapped_column(String, default="false")
    description: Mapped[str] = mapped_column(Text, default="")


class VariableEffect(Base):
    __tablename__ = "variable_effects"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), index=True)
    variable_id: Mapped[str] = mapped_column(ForeignKey("variables.id", ondelete="RESTRICT"), index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    operation: Mapped[str] = mapped_column(String, default="set")
    value: Mapped[str] = mapped_column(Text, default="")
    timing: Mapped[str] = mapped_column(String, default="exit")


class NodeRevision(Base):
    __tablename__ = "node_revisions"
    __table_args__ = (UniqueConstraint("node_id", "sequence", name="uq_node_revisions_node_sequence"),)
    id: Mapped[str] = mapped_column(String, primary_key=True)
    node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String, default="automatic")
    summary: Mapped[str] = mapped_column(String, default="")
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String, index=True)
    restored_from_id: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[str] = mapped_column(String, default=now_iso, index=True)


class Character(Base):
    __tablename__ = "characters"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String, index=True)
    role: Mapped[str] = mapped_column(String, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String, default="draft")


class Location(Base):
    __tablename__ = "locations"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String, index=True)
    region: Mapped[str] = mapped_column(String, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String, default="draft")


class NodeCharacter(Base):
    __tablename__ = "node_characters"
    __table_args__ = (UniqueConstraint("node_id", "character_id", name="uq_node_characters_node_character"),)
    node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), primary_key=True)
    character_id: Mapped[str] = mapped_column(ForeignKey("characters.id", ondelete="RESTRICT"), primary_key=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    kind: Mapped[str] = mapped_column(String, default="scene")
    name: Mapped[str] = mapped_column(String)
    relative_path: Mapped[str] = mapped_column(Text)
    web_path: Mapped[str] = mapped_column(Text)
    thumbnail_path: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(String)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    hash: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[str] = mapped_column(String, default="draft")
    annotation_json: Mapped[str] = mapped_column(Text, default='{"version":1,"items":[],"updated_at":""}')


class AssetUsage(Base):
    __tablename__ = "asset_usages"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str] = mapped_column(String)
    entity_id: Mapped[str] = mapped_column(String, index=True)
    usage_role: Mapped[str] = mapped_column(String, default="cover")
    caption: Mapped[str] = mapped_column(Text, default="")


class Attachment(Base):
    __tablename__ = "attachments"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    node_id: Mapped[str] = mapped_column(ForeignKey("story_nodes.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(String, default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    hash: Mapped[str] = mapped_column(String, index=True)
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
