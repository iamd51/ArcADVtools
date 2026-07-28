"""Add non-destructive asset annotation overlays.

Revision ID: 0004_asset_annotations
Revises: 0003_node_revisions
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_asset_annotations"
down_revision: Union[str, Sequence[str], None] = "0003_node_revisions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


EMPTY_OVERLAY = '{"version":1,"items":[],"updated_at":""}'


def upgrade() -> None:
    with op.batch_alter_table("assets") as batch_op:
        batch_op.add_column(sa.Column("annotation_json", sa.Text(), nullable=False, server_default=EMPTY_OVERLAY))


def downgrade() -> None:
    with op.batch_alter_table("assets") as batch_op:
        batch_op.drop_column("annotation_json")
