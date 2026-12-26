"""slot_events rows older than a week are compressed.

NFR-7: a busy lot writes about ten thousand rows an hour, 330 bytes each with their indexes, so
the year that is kept took 29 GB of the 20 the requirement allows for everything. Compressed by
TimescaleDB they take about 31 bytes each. Nothing is left out: every read, a repeated insert and
the one-year retention work on a compressed chunk as on any other.

One segment holds one bay seen by one source, which is how the evaluation, the history and the
statistics read them. event_id is in the order so that a repeated insert finds its row.

A running installation compresses its old chunks when the policy first runs, a few seconds a
month of data. The downgrade puts every row back before it goes.

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

COMPRESS_AFTER_DAYS = 7


def upgrade() -> None:
    op.execute(
        "ALTER TABLE slot_events SET (timescaledb.compress, "
        "timescaledb.compress_segmentby = 'slot_id, source', "
        "timescaledb.compress_orderby = 'ts DESC, event_id')"
    )
    op.execute(
        "SELECT add_compression_policy('slot_events', "
        f"compress_after => INTERVAL '{COMPRESS_AFTER_DAYS} days')"
    )


def downgrade() -> None:
    op.execute("SELECT remove_compression_policy('slot_events')")
    op.execute("SELECT decompress_chunk(c, true) FROM show_chunks('slot_events') c")
    op.execute("ALTER TABLE slot_events SET (timescaledb.compress = false)")
