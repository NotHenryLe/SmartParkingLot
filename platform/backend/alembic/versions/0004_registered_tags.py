"""Registered tags and one active fee policy per class, enforced in the database.

Spec: docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md section 4.7

No columns: plan 1's migration 0002 added cards.kind, cards.vehicle_id, the
vehicle owner fields and every fee policy field. This adds the rules the API
already keeps, so a bug or a hand-written query cannot break them either.

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The API has kept one active policy per class since plan 1, but rows from
    # before it may not. Keep the lowest id of each class, which is the one
    # get_active_policy already bills with, so no charge changes.
    op.execute(
        """
        UPDATE fee_policy SET is_active = FALSE
         WHERE is_active
           AND id NOT IN (
             SELECT min(id) FROM fee_policy WHERE is_active
              GROUP BY COALESCE(vehicle_class, '')
           )
        """
    )
    op.execute(
        "ALTER TABLE cards ADD CONSTRAINT ck_cards_registered_has_vehicle "
        "CHECK (kind <> 'registered' OR vehicle_id IS NOT NULL)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_cards_registered_vehicle ON cards (vehicle_id) "
        "WHERE kind = 'registered'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_fee_policy_active_class "
        "ON fee_policy ((COALESCE(vehicle_class, ''))) WHERE is_active"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_fee_policy_active_class")
    op.execute("DROP INDEX IF EXISTS uq_cards_registered_vehicle")
    op.execute("ALTER TABLE cards DROP CONSTRAINT IF EXISTS ck_cards_registered_has_vehicle")
