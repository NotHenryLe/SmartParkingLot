"""Motorbike lot: vehicle class, lot-plan geometry, registered cards, flat fees.

Spec: docs/superpowers/specs/2026-09-09-motorbike-lot-design.md

Every enum column is VARCHAR-only (models.base.enum_column: no CHECK
constraint - invalid values are rejected by application code, not by the
database), never a native PostgreSQL ENUM, so adding a class later stays an
ordinary migration.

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


# ---------------------------------------------------------------------------
# Convergence guards.
#
# Migration 0001 does NOT create tables with explicit op.create_table() calls
# - its upgrade() is a single `SQLModel.metadata.create_all(connection)`,
# which builds every table from whatever columns are declared on the LIVE
# SQLModel classes at the moment 0001 actually *runs*, not from a snapshot
# frozen when 0001 was written. 0001 is therefore NOT immutable: its output
# changes whenever app/models/core.py changes.
#
# This migration adds vehicle_class / registered-card / flat-fee columns to
# the models. Those columns are now part of the live metadata, so on a FRESH
# database `alembic upgrade 0001` already creates every table containing
# them (plus the indexes create_all() derives from each column's
# index=True, plus the cards->vehicles FK) - and a bare op.add_column /
# op.create_index in this migration would then try to create the same thing
# a second time and fail (e.g. DuplicateColumn: column "accepts" of relation
# "slots" already exists). A bare op.create_foreign_key is a DIFFERENT kind
# of danger, not a fail-safe one: PostgreSQL does not error on a second FK
# over the same columns, it silently creates a second, differently-named
# constraint (create_all's is the unnamed FK's default
# `cards_vehicle_id_fkey`; an unguarded op.create_foreign_key here would add
# a second one). That is exactly why the FK is named explicitly on the model
# (`fk_cards_vehicle_id`) - naming it is what lets the guard below find it by
# that name and skip, on both a fresh database and one migrated from before
# this feature existed. On a database created BEFORE these model changes,
# 0001's create_all() did NOT produce these columns, so 0002 must still
# create them normally.
#
# Both starting states are real - a fresh dev/CI database vs. one migrated
# before this feature existed - and this migration has to converge from
# EITHER one. So every mutating call below is routed through one of these
# "if missing" / "if exists" helpers, which check the live connection via
# SQLAlchemy's inspector before acting, instead of calling `op` directly.
#
# These are not superstition - delete them and `alembic upgrade head` breaks
# on any fresh database. The real long-term fix is rewriting 0001 with
# explicit op.create_table() calls so it stops depending on live model
# state; that's a tracked follow-up, not done here because it means
# hand-writing ~12 table definitions that cannot be verified without a live
# database, which is riskier than guarding 0002.
# ---------------------------------------------------------------------------


def _add_column_if_missing(table: str, column: sa.Column) -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {col["name"] for col in inspector.get_columns(table)}
    if column.name not in existing:
        op.add_column(table, column)


def _create_index_if_missing(index_name: str, table: str, columns: list[str], **kwargs) -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {idx["name"] for idx in inspector.get_indexes(table)}
    if index_name not in existing:
        op.create_index(index_name, table, columns, **kwargs)


def _create_fk_if_missing(
    fk_name: str,
    table: str,
    referent_table: str,
    local_cols: list[str],
    remote_cols: list[str],
    **kwargs,
) -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {fk["name"] for fk in inspector.get_foreign_keys(table)}
    if fk_name not in existing:
        op.create_foreign_key(fk_name, table, referent_table, local_cols, remote_cols, **kwargs)


def _drop_column_if_exists(table: str, column_name: str) -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {col["name"] for col in inspector.get_columns(table)}
    if column_name in existing:
        op.drop_column(table, column_name)


def _drop_index_if_exists(index_name: str, table: str) -> None:
    inspector = sa.inspect(op.get_bind())
    existing = {idx["name"] for idx in inspector.get_indexes(table)}
    if index_name in existing:
        op.drop_index(index_name, table_name=table)


def _drop_constraint_if_exists(constraint_name: str, table: str, type_: str) -> None:
    inspector = sa.inspect(op.get_bind())
    if type_ == "foreignkey":
        existing = {fk["name"] for fk in inspector.get_foreign_keys(table)}
    else:
        raise NotImplementedError(f"_drop_constraint_if_exists: type_={type_!r} not supported")
    if constraint_name in existing:
        op.drop_constraint(constraint_name, table, type_=type_)


def upgrade() -> None:
    # See the "Convergence guards" comment above the helpers for why every
    # call below goes through a guard instead of calling `op` directly: on a
    # fresh database, migration 0001's create_all() already created these
    # columns/indexes/FK, so an unguarded call here would raise
    # DuplicateColumn (or the index/FK equivalent).
    _add_column_if_missing("slots", sa.Column("accepts", VEHICLE_CLASS, nullable=False, server_default="car"))
    _create_index_if_missing("ix_slots_accepts", "slots", ["accepts"])
    _add_column_if_missing("slots", sa.Column("map_polygon", JSONB(), nullable=True))

    _add_column_if_missing("zones", sa.Column("accepts", VEHICLE_CLASS, nullable=False, server_default="car"))
    _add_column_if_missing("zones", sa.Column("map_label", sa.String(32), nullable=True))

    _add_column_if_missing("vehicles", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    _create_index_if_missing("ix_vehicles_vehicle_class", "vehicles", ["vehicle_class"])
    _add_column_if_missing("vehicles", sa.Column("owner_name", sa.String(128), nullable=True))
    _add_column_if_missing("vehicles", sa.Column("owner_ref", sa.String(64), nullable=True))
    _create_index_if_missing("ix_vehicles_owner_ref", "vehicles", ["owner_ref"])

    _add_column_if_missing("cards", sa.Column("kind", CARD_KIND, nullable=False, server_default="guest"))
    _add_column_if_missing("cards", sa.Column("vehicle_id", sa.Integer(), nullable=True))
    _create_fk_if_missing(
        "fk_cards_vehicle_id", "cards", "vehicles", ["vehicle_id"], ["id"], ondelete="SET NULL"
    )
    _create_index_if_missing("ix_cards_vehicle_id", "cards", ["vehicle_id"])

    _add_column_if_missing("sessions", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    _create_index_if_missing("ix_sessions_vehicle_class", "sessions", ["vehicle_class"])

    _add_column_if_missing("fee_policy", sa.Column("vehicle_class", VEHICLE_CLASS, nullable=True))
    _create_index_if_missing("ix_fee_policy_vehicle_class", "fee_policy", ["vehicle_class"])
    _add_column_if_missing("fee_policy", sa.Column("mode", FEE_MODE, nullable=False, server_default="block"))
    _add_column_if_missing("fee_policy", sa.Column("flat_fee", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing("fee_policy", sa.Column("night_flat_fee", sa.Integer(), nullable=True))
    _add_column_if_missing("fee_policy", sa.Column("night_from", sa.Time(), nullable=True))
    _add_column_if_missing(
        "fee_policy", sa.Column("night_basis", NIGHT_BASIS, nullable=False, server_default="overlap")
    )
    _add_column_if_missing("fee_policy", sa.Column("curfew_at", sa.Time(), nullable=True))
    _add_column_if_missing(
        "fee_policy", sa.Column("overtime_block_minutes", sa.Integer(), nullable=False, server_default="60")
    )
    _add_column_if_missing(
        "fee_policy", sa.Column("overtime_block_fee", sa.Integer(), nullable=False, server_default="0")
    )
    _add_column_if_missing("fee_policy", sa.Column("overnight_fee", sa.Integer(), nullable=True))


def downgrade() -> None:
    # Symmetrical to upgrade(): downgrade() can also run against a database
    # that never had some of these indexes/columns actually created by THIS
    # migration's upgrade() (e.g. a fresh database's 0001 already made them,
    # upgrade() therefore skipped them, so a bare drop here would fail on
    # "does not exist" just as the bare add would have failed on "already
    # exists"). Every drop below is guarded the same way.
    for index, table in [
        ("ix_fee_policy_vehicle_class", "fee_policy"),
        ("ix_sessions_vehicle_class", "sessions"),
        ("ix_cards_vehicle_id", "cards"),
        ("ix_vehicles_owner_ref", "vehicles"),
        ("ix_vehicles_vehicle_class", "vehicles"),
        ("ix_slots_accepts", "slots"),
    ]:
        _drop_index_if_exists(index, table)
    _drop_constraint_if_exists("fk_cards_vehicle_id", "cards", type_="foreignkey")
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
            _drop_column_if_exists(table, column)
