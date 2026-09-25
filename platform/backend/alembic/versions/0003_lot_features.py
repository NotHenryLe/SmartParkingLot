"""Lot features: the plazas, roads and aisles drawn on the lot plan.

Spec: docs/superpowers/specs/2026-09-15-lot-map-2a-design.md section 3.2

The first migration after 0001 was frozen (plan 2a task 1). It needs no
inspector guards: 0001 no longer creates tables from the live models, so this
table exists on no database before this migration runs.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

LOT_FEATURE_KIND = sa.Enum(
    "plaza", "road", "aisle", name="lotfeaturekind", native_enum=False, length=32
)


def upgrade() -> None:
    op.create_table(
        "lot_features",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", LOT_FEATURE_KIND, nullable=False),
        sa.Column("label", sa.String(64), nullable=True),
        sa.Column("polygon", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("lot_features")
