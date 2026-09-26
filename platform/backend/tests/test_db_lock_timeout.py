"""Every backend database connection gives up on a lock after
DB_LOCK_TIMEOUT_MS - spec 2026-09-26 section 4.4."""

import pytest
from sqlalchemy import text

from app.db import SessionLocal, WorkerSessionLocal

pytestmark = pytest.mark.db


@pytest.mark.parametrize("sessions", [SessionLocal, WorkerSessionLocal], ids=["http", "worker"])
async def test_a_backend_connection_waits_at_most_five_seconds_for_a_lock(fresh_db, sessions):
    async with sessions() as db:
        assert (await db.execute(text("SHOW lock_timeout"))).scalar_one() == "5s"
