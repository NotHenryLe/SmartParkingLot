"""Motorbike lot: vehicle class, lot-plan geometry, registered cards, flat fees.

Spec: docs/superpowers/specs/2026-09-09-motorbike-lot-design.md

Every enum column is VARCHAR + CHECK (models.base.enum_column), never a native
PostgreSQL ENUM, so adding a class later stays an ordinary migration.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

VEHICLE_CLASS = sa.Enum("motorbike", "car", name="vehicleclass", native_enum=False, length=32)
CARD_KIND = sa.Enum("guest", "registered", name="cardkind", native_enum=False, length=32)
FEE_MODE = sa.Enum("flat", "block", name="feemode", native_enum=False, length=32)
NIGHT_BASIS = sa.Enum("entry", "exit", "overlap", name="nightbasis", native_enum=False, length=32)


def upgrade() -> None:
    op.add_column("slots", sa.Column("accepts", VEHICLE_CLASS, nullable=False, server_default="car"))
    op.create_index("ix_slots_accepts", "slots", ["accepts"])
    op.add_column("slots", sa.Column("map_polygon", JSONB(), nullable=True))

    op.add_column("zones", sa.Column("accepts", VEHICLE_CLASS, nullable=False, server_default="car"))
    op.add_column("zones", sa.Column("map_label", sa.String(32), nullable=True))

    op.add_column("vehicles", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    op.create_index("ix_vehicles_vehicle_class", "vehicles", ["vehicle_class"])
    op.add_column("vehicles", sa.Column("owner_name", sa.String(128), nullable=True))
    op.add_column("vehicles", sa.Column("owner_ref", sa.String(64), nullable=True))
    op.create_index("ix_vehicles_owner_ref", "vehicles", ["owner_ref"])

    op.add_column("cards", sa.Column("kind", CARD_KIND, nullable=False, server_default="guest"))
    op.add_column("cards", sa.Column("vehicle_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_cards_vehicle_id", "cards", "vehicles", ["vehicle_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_cards_vehicle_id", "cards", ["vehicle_id"])

    op.add_column("sessions", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    op.create_index("ix_sessions_vehicle_class", "sessions", ["vehicle_class"])

    op.add_column("fee_policy", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    op.create_index("ix_fee_policy_vehicle_class", "fee_policy", ["vehicle_class"])
    op.add_column("fee_policy", sa.Column("mode", FEE_MODE, nullable=False, server_default="block"))
    op.add_column("fee_policy", sa.Column("flat_fee", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("fee_policy", sa.Column("night_flat_fee", sa.Integer(), nullable=True))
    op.add_column("fee_policy", sa.Column("night_from", sa.Time(), nullable=True))
    op.add_column("fee_policy", sa.Column("night_basis", NIGHT_BASIS, nullable=False, server_default="overlap"))
    op.add_column("fee_policy", sa.Column("curfew_at", sa.Time(), nullable=True))
    op.add_column("fee_policy", sa.Column("overtime_block_minutes", sa.Integer(), nullable=False, server_default="60"))
    op.add_column("fee_policy", sa.Column("overtime_block_fee", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("fee_policy", sa.Column("overnight_fee", sa.Integer(), nullable=True))


def downgrade() -> None:
    for index, table in [
        ("ix_fee_policy_vehicle_class", "fee_policy"),
        ("ix_sessions_vehicle_class", "sessions"),
        ("ix_cards_vehicle_id", "cards"),
        ("ix_vehicles_owner_ref", "vehicles"),
        ("ix_vehicles_vehicle_class", "vehicles"),
        ("ix_slots_accepts", "slots"),
    ]:
        op.drop_index(index, table_name=table)
    op.drop_constraint("fk_cards_vehicle_id", "cards", type_="foreignkey")
    for table, columns in [
        ("fee_policy", ["overnight_fee", "overtime_block_fee", "overtime_block_minutes",
                        "curfew_at", "night_basis", "night_from", "night_flat_fee",
                        "flat_fee", "mode", "vehicle_class"]),
        ("sessions", ["vehicle_class"]),
        ("cards", ["vehicle_id", "kind"]),
        ("vehicles", ["owner_ref", "owner_name", "vehicle_class"]),
        ("zones", ["map_label", "accepts"]),
        ("slots", ["map_polygon", "accepts"]),
    ]:
        for column in columns:
            op.drop_column(table, column)
