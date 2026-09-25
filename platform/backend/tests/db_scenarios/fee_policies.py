"""The fee policy endpoints against a real PostgreSQL - spec 2026-09-17 section 4.5.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
freshly migrated throwaway database, never on `spl`. The route functions are
called directly with a real session: this repository has no HTTP test client,
and the database is what the checks are about.
"""

import asyncio
from datetime import time

from fastapi import HTTPException
from sp_schemas import FeeMode, UserRole, VehicleClass
from sp_schemas.api import FeePolicyIn, FeeQuoteDraft
from sqlalchemy import func, select

from app.api.v1 import admin_misc
from app.db import WorkerSessionLocal
from app.models import FeePolicy, User

ADMIN_ID = 0


def moto(**overrides) -> FeePolicyIn:
    fields = dict(
        name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT,
        flat_fee=2_000, night_flat_fee=3_000, night_from=time(18, 0), curfew_at=time(21, 0),
        overtime_block_fee=10_000, overnight_fee=50_000,
    )
    fields.update(overrides)
    return FeePolicyIn(**fields)


async def as_admin(route, *args):
    """Call a route in its own session, as each request has its own. A refused
    call rolls its session back, which expires every object loaded in it, so
    sharing one session across calls would break the next audit()."""
    async with WorkerSessionLocal() as db:
        admin = await db.get(User, ADMIN_ID)
        return await route(*args, db, admin, None)


async def active_names() -> list[str]:
    async with WorkerSessionLocal() as db:
        rows = await db.execute(
            select(FeePolicy.name).where(FeePolicy.is_active.is_(True)).order_by(FeePolicy.id)
        )
        return list(rows.scalars())


async def expect_422(route, *args, field: str) -> None:
    try:
        await as_admin(route, *args)
    except HTTPException as exc:
        assert exc.status_code == 422, exc.detail
        assert any(
            field in (error["loc"][-1], error["msg"].split(":")[0].replace("Value error, ", ""))
            for error in exc.detail
        ), exc.detail
    else:
        raise AssertionError(f"expected a 422 about {field}")


async def main() -> None:
    global ADMIN_ID
    async with WorkerSessionLocal() as db:
        admin = User(username="harness-admin", password_hash="x", role=UserRole.ADMIN)
        db.add(admin)
        await db.commit()
        ADMIN_ID = admin.id

    first = await as_admin(admin_misc.create_fee_policy, moto(name="Moto 1"))
    second = await as_admin(admin_misc.create_fee_policy, moto(name="Moto 2"))
    assert await active_names() == ["Default hourly", "Moto 2"], await active_names()

    # Re-activating the OLDER policy: its id is lower, the statement order that
    # trips the unique index when the switch-off is not flushed first. The body
    # carries only name and is_active; the flat fields survive the merge.
    await as_admin(
        admin_misc.patch_fee_policy, first.id, FeePolicyIn(name="Moto 1", is_active=True)
    )
    assert await active_names() == ["Default hourly", "Moto 1"], await active_names()
    async with WorkerSessionLocal() as db:
        saved = await db.get(FeePolicy, first.id)
        assert (saved.mode, saved.overnight_fee) == (FeeMode.FLAT, 50_000), saved

    # Moving an active policy to another class switches off THAT class's policy.
    await as_admin(
        admin_misc.create_fee_policy,
        FeePolicyIn(name="Car", vehicle_class=VehicleClass.CAR, mode=FeeMode.FLAT, flat_fee=0),
    )
    await as_admin(
        admin_misc.patch_fee_policy,
        second.id,
        FeePolicyIn(name="Moto 2 as car", vehicle_class=VehicleClass.CAR, is_active=True),
    )
    assert await active_names() == [
        "Default hourly", "Moto 1", "Moto 2 as car"
    ], await active_names()

    # The overnight guard, on create and on patch.
    await expect_422(
        admin_misc.create_fee_policy,
        moto(name="Cheap night", overnight_fee=33_000),
        field="overnight_fee",
    )
    await expect_422(
        admin_misc.patch_fee_policy,
        first.id,
        FeePolicyIn(name="Moto 1", overnight_fee=20_000),
        field="overnight_fee",
    )

    # A merged policy that breaks the flat rules is a 422 naming the field.
    await expect_422(
        admin_misc.patch_fee_policy,
        first.id,
        FeePolicyIn(name="Moto 1", night_from=None),
        field="night_from",
    )
    assert await active_names() == [
        "Default hourly", "Moto 1", "Moto 2 as car"
    ], "a refused save changed nothing"

    # A draft quote writes nothing. 20:00 -> 23:30 is 33,000 (spec 2026-09-09 section 5.1).
    async with WorkerSessionLocal() as db:
        before = await db.scalar(select(func.count()).select_from(FeePolicy))
        admin = await db.get(User, ADMIN_ID)
        quote = await admin_misc.fee_quote_draft(
            FeeQuoteDraft(
                policy=moto(),
                entry_ts="2026-09-17T20:00:00+07:00",
                exit_ts="2026-09-17T23:30:00+07:00",
            ),
            admin,
        )
        assert (quote.fee, quote.policy_id) == (33_000, None), quote
        assert await db.scalar(select(func.count()).select_from(FeePolicy)) == before

    print("FEE POLICIES OK")


asyncio.run(main())
