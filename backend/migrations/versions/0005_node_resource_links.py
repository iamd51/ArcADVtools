"""Link story nodes to stable character and location records.

Revision ID: 0005_node_resource_links
Revises: 0004_asset_annotations
"""
from typing import Sequence, Union
import re

from alembic import op
import sqlalchemy as sa


revision: str = "0005_node_resource_links"
down_revision: Union[str, Sequence[str], None] = "0004_asset_annotations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CHARACTER_SEPARATOR = re.compile(r"[、,，;；]+")


def upgrade() -> None:
    # SQLite batch table rebuilds can fire ON DELETE cascades on child tables while
    # replacing story_nodes. A direct nullable column addition preserves every
    # existing edge, document, script and attachment in place.
    op.add_column("story_nodes", sa.Column("location_id", sa.String(), nullable=True))
    op.create_index("ix_story_nodes_location_id", "story_nodes", ["location_id"])

    op.create_table(
        "node_characters",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("character_id", sa.String(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["character_id"], ["characters.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("node_id", "character_id"),
        sa.UniqueConstraint("node_id", "character_id", name="uq_node_characters_node_character"),
    )
    op.create_index("ix_node_characters_character_id", "node_characters", ["character_id"])

    connection = op.get_bind()
    rows = connection.execute(sa.text(
        "SELECT n.id, c.project_id, n.location, n.characters "
        "FROM story_nodes n JOIN chapters c ON c.id = n.chapter_id"
    )).mappings().all()
    characters = connection.execute(sa.text("SELECT id, project_id, name FROM characters")).mappings().all()
    locations = connection.execute(sa.text("SELECT id, project_id, name FROM locations")).mappings().all()
    character_by_name = {(row["project_id"], row["name"].strip()): row["id"] for row in characters if row["name"].strip()}
    location_by_name = {(row["project_id"], row["name"].strip()): row["id"] for row in locations if row["name"].strip()}

    for row in rows:
        location_id = location_by_name.get((row["project_id"], (row["location"] or "").strip()))
        if location_id:
            connection.execute(sa.text("UPDATE story_nodes SET location_id = :location_id WHERE id = :node_id"), {"location_id": location_id, "node_id": row["id"]})
        seen: set[str] = set()
        for sort_order, raw_name in enumerate(CHARACTER_SEPARATOR.split(row["characters"] or ""), start=1):
            name = raw_name.strip()
            character_id = character_by_name.get((row["project_id"], name))
            if not character_id or character_id in seen:
                continue
            seen.add(character_id)
            connection.execute(sa.text(
                "INSERT INTO node_characters (node_id, character_id, sort_order) "
                "VALUES (:node_id, :character_id, :sort_order)"
            ), {"node_id": row["id"], "character_id": character_id, "sort_order": sort_order})


def downgrade() -> None:
    op.drop_index("ix_node_characters_character_id", table_name="node_characters")
    op.drop_table("node_characters")
    op.drop_index("ix_story_nodes_location_id", table_name="story_nodes")
    op.drop_column("story_nodes", "location_id")
