"""The recognitions and recognition_settings tables.

Plan 4c: an uploaded image's analysis and the operator's label for it, and the
one saved document of judging settings (no row means the defaults).

No inspector guards: 0001 is frozen, so no database has these tables before
this migration runs.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=32)


VEHICLE_CLASS = ("motorbike", "car")
VEHICLE_TYPE = (
    "sedan", "suv_crossover", "hatchback", "pickup", "van_minibus", "truck",
    "scooter", "underbone", "manual_moto", "big_bike", "electric_moto", "other",
)
COLOR_NAME = (
    "white", "black", "silver", "grey", "red", "blue", "green", "yellow",
    "orange", "brown_beige", "other",
)
PLATE_LINE_TYPE = ("single", "double")


def upgrade() -> None:
    op.create_table(
        "recognitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "uploaded_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("image_ref", sa.String(512), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=True),
        sa.Column("model_set", sa.String(16), nullable=False),
        sa.Column("analysis", JSONB(), nullable=False),
        sa.Column("embeddings", sa.LargeBinary(), nullable=True),
        sa.Column("plate_norm", sa.String(16), nullable=True),
        sa.Column("plate_conf", sa.Float(), nullable=True),
        sa.Column("vehicle_class", _enum("vehicleclass", *VEHICLE_CLASS), nullable=True),
        sa.Column("vehicle_type", _enum("vehicletype", *VEHICLE_TYPE), nullable=True),
        sa.Column("color", _enum("colorname", *COLOR_NAME), nullable=True),
        sa.Column("label_plate", sa.String(16), nullable=True),
        sa.Column("label_line_type", _enum("platelinetype", *PLATE_LINE_TYPE), nullable=True),
        sa.Column("label_class", _enum("vehicleclass", *VEHICLE_CLASS), nullable=True),
        sa.Column("label_type", _enum("vehicletype", *VEHICLE_TYPE), nullable=True),
        sa.Column("label_color", _enum("colorname", *COLOR_NAME), nullable=True),
        sa.Column("label_unusable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "labelled_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("labelled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_recognitions_created_at", "recognitions", ["created_at"])
    op.create_index("ix_recognitions_model_set", "recognitions", ["model_set"])
    op.create_index("ix_recognitions_labelled_at", "recognitions", ["labelled_at"])
    op.create_table(
        "recognition_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("values", JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint("id = 1", name="ck_recognition_settings_single_row"),
    )


def downgrade() -> None:
    op.drop_table("recognition_settings")
    op.drop_index("ix_recognitions_labelled_at", table_name="recognitions")
    op.drop_index("ix_recognitions_model_set", table_name="recognitions")
    op.drop_index("ix_recognitions_created_at", table_name="recognitions")
    op.drop_table("recognitions")
