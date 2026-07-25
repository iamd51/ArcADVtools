"""Add structured variable effects to story nodes.

Revision ID: 0002_variable_effects
Revises: 0001_initial
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_variable_effects"
down_revision: Union[str, Sequence[str], None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "variable_effects",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("variable_id", sa.String(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("timing", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["node_id"], ["story_nodes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["variable_id"], ["variables.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_variable_effects_node_id", "variable_effects", ["node_id"])
    op.create_index("ix_variable_effects_variable_id", "variable_effects", ["variable_id"])


def downgrade() -> None:
    op.drop_index("ix_variable_effects_variable_id", table_name="variable_effects")
    op.drop_index("ix_variable_effects_node_id", table_name="variable_effects")
    op.drop_table("variable_effects")
