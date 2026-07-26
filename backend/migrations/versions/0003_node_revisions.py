"""Add node revision snapshots.

Revision ID: 0003_node_revisions
Revises: 0002_variable_effects
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_node_revisions"
down_revision: Union[str, Sequence[str], None] = "0002_variable_effects"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "node_revisions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("snapshot_json", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(), nullable=False),
        sa.Column("restored_from_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("node_id", "sequence", name="uq_node_revisions_node_sequence"),
    )
    op.create_index("ix_node_revisions_node_id", "node_revisions", ["node_id"])
    op.create_index("ix_node_revisions_content_hash", "node_revisions", ["content_hash"])
    op.create_index("ix_node_revisions_created_at", "node_revisions", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_node_revisions_created_at", table_name="node_revisions")
    op.drop_index("ix_node_revisions_content_hash", table_name="node_revisions")
    op.drop_index("ix_node_revisions_node_id", table_name="node_revisions")
    op.drop_table("node_revisions")
