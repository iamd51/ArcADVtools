"""Initial story project schema.

Revision ID: 0001_initial
Revises:
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("language", sa.String(), nullable=False),
        sa.Column("settings_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "chapters",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chapters_project_id", "chapters", ["project_id"])
    op.create_table(
        "story_nodes",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("chapter_id", sa.String(), nullable=False),
        sa.Column("readable_id", sa.String(), nullable=False),
        sa.Column("node_type", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("position_x", sa.Integer(), nullable=False),
        sa.Column("position_y", sa.Integer(), nullable=False),
        sa.Column("location", sa.String(), nullable=False),
        sa.Column("time", sa.String(), nullable=False),
        sa.Column("characters", sa.String(), nullable=False),
        sa.Column("developer_notes", sa.Text(), nullable=False),
        sa.Column("cover_url", sa.Text(), nullable=False),
        sa.Column("condition_expression", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_story_nodes_chapter_id", "story_nodes", ["chapter_id"])
    op.create_index("ix_story_nodes_readable_id", "story_nodes", ["readable_id"])
    op.create_table(
        "story_edges",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("source_node_id", sa.String(), nullable=False),
        sa.Column("target_node_id", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("edge_type", sa.String(), nullable=False),
        sa.Column("condition_expression", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["source_node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_story_edges_source_node_id", "story_edges", ["source_node_id"])
    op.create_index("ix_story_edges_target_node_id", "story_edges", ["target_node_id"])
    op.create_table(
        "node_documents",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("tiptap_json", sa.Text(), nullable=False),
        sa.Column("plain_text", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("node_id"),
    )
    op.create_table(
        "script_blocks",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("block_type", sa.String(), nullable=False),
        sa.Column("speaker", sa.String(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("expression", sa.String(), nullable=False),
        sa.Column("command", sa.Text(), nullable=False),
        sa.Column("background", sa.String(), nullable=False),
        sa.Column("sound", sa.String(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_script_blocks_node_id", "script_blocks", ["node_id"])
    op.create_table(
        "variables",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("data_type", sa.String(), nullable=False),
        sa.Column("initial_value", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_variables_name", "variables", ["name"])
    op.create_index("ix_variables_project_id", "variables", ["project_id"])
    op.create_table(
        "characters",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_characters_name", "characters", ["name"])
    op.create_index("ix_characters_project_id", "characters", ["project_id"])
    op.create_table(
        "locations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("region", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_locations_name", "locations", ["name"])
    op.create_index("ix_locations_project_id", "locations", ["project_id"])
    op.create_table(
        "assets",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("project_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("relative_path", sa.Text(), nullable=False),
        sa.Column("web_path", sa.Text(), nullable=False),
        sa.Column("thumbnail_path", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.String(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("hash", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assets_hash", "assets", ["hash"])
    op.create_index("ix_assets_project_id", "assets", ["project_id"])
    op.create_table(
        "asset_usages",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("asset_id", sa.String(), nullable=False),
        sa.Column("entity_type", sa.String(), nullable=False),
        sa.Column("entity_id", sa.String(), nullable=False),
        sa.Column("usage_role", sa.String(), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_asset_usages_asset_id", "asset_usages", ["asset_id"])
    op.create_index("ix_asset_usages_entity_id", "asset_usages", ["entity_id"])
    op.create_table(
        "attachments",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("relative_path", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_attachments_hash", "attachments", ["hash"])
    op.create_index("ix_attachments_node_id", "attachments", ["node_id"])


def downgrade() -> None:
    op.drop_index("ix_attachments_node_id", table_name="attachments")
    op.drop_index("ix_attachments_hash", table_name="attachments")
    op.drop_table("attachments")
    op.drop_index("ix_asset_usages_entity_id", table_name="asset_usages")
    op.drop_index("ix_asset_usages_asset_id", table_name="asset_usages")
    op.drop_table("asset_usages")
    op.drop_index("ix_assets_project_id", table_name="assets")
    op.drop_index("ix_assets_hash", table_name="assets")
    op.drop_table("assets")
    op.drop_index("ix_locations_project_id", table_name="locations")
    op.drop_index("ix_locations_name", table_name="locations")
    op.drop_table("locations")
    op.drop_index("ix_characters_project_id", table_name="characters")
    op.drop_index("ix_characters_name", table_name="characters")
    op.drop_table("characters")
    op.drop_index("ix_variables_project_id", table_name="variables")
    op.drop_index("ix_variables_name", table_name="variables")
    op.drop_table("variables")
    op.drop_index("ix_script_blocks_node_id", table_name="script_blocks")
    op.drop_table("script_blocks")
    op.drop_table("node_documents")
    op.drop_index("ix_story_edges_target_node_id", table_name="story_edges")
    op.drop_index("ix_story_edges_source_node_id", table_name="story_edges")
    op.drop_table("story_edges")
    op.drop_index("ix_story_nodes_readable_id", table_name="story_nodes")
    op.drop_index("ix_story_nodes_chapter_id", table_name="story_nodes")
    op.drop_table("story_nodes")
    op.drop_index("ix_chapters_project_id", table_name="chapters")
    op.drop_table("chapters")
    op.drop_table("projects")
