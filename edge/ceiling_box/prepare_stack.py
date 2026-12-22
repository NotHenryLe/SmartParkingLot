"""Give the ceiling box's own stack the lot it needs: zones, bays, the site plan and
the fee policies, with C1-1 shown from the ultrasonic sensor.

Run inside that stack's backend container, never on the live one. In PowerShell, from
the repository's root:

    Get-Content edge/ceiling_box/prepare_stack.py |
        docker compose -p spl-box -f platform/docker-compose.yml `
            -f edge/ceiling_box/compose.box.yml exec -T backend python -

It refuses (exit 2) unless ENVIRONMENT is ceiling-box and there is no parking session.
Running it again gives the same result. ASCII only: Windows PowerShell spoils other
characters when it pipes a file into docker."""

import sys

from app.config import settings
from app.models import ParkingSession, Slot, Zone
from scripts.seed import seed_fee_policies, seed_lot, seed_site
from sp_schemas import PrimarySource
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

ENVIRONMENT = "ceiling-box"
BAY = "C1-1"


def refuse(reason: str) -> int:
    print(f"prepare_stack: refused: {reason}", file=sys.stderr)
    return 2


def main() -> int:
    if settings.environment != ENVIRONMENT:
        return refuse(f"ENVIRONMENT is {settings.environment!r}, not {ENVIRONMENT!r}")
    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        sessions = session.execute(select(func.count()).select_from(ParkingSession)).scalar_one()
        if sessions:
            return refuse(f"this database has {sessions} parking session(s)")
        seed_lot(session)
        seed_site(session)
        seed_fee_policies(session)
        bay = session.execute(select(Slot).where(Slot.code == BAY)).scalar_one()
        bay.primary_source = PrimarySource.ULTRASONIC
        session.commit()
        zones = session.execute(select(func.count()).select_from(Zone)).scalar_one()
        bays = session.execute(
            select(func.count()).select_from(Slot).where(Slot.is_active.is_(True))
        ).scalar_one()
        print(f"{zones} zones, {bays} bays, {BAY} primary={bay.primary_source.value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
