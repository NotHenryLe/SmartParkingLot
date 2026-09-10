"""Alert creation, shared by every service.

Its own module so that session_engine, linker and health can all raise alerts
without importing one another.
"""

import logging
from datetime import datetime, timezone

from sp_schemas.enums import AlertKind, AlertSeverity
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import bus
from ..models import Alert

log = logging.getLogger(__name__)


async def raise_alert(
    session: AsyncSession,
    kind: AlertKind,
    severity: AlertSeverity,
    message: str,
    entity: str | None = None,
    entity_id: str | None = None,
) -> None:
    """Add an alert to the current transaction and fan it out to the dashboard.

    The row is added, not committed: the caller decides the transaction boundary,
    so an alert never survives a rollback of the thing it describes.
    """
    now = datetime.now(timezone.utc)
    session.add(
        Alert(
            ts=now,
            kind=kind,
            severity=severity,
            message=message,
            entity=entity,
            entity_id=entity_id,
        )
    )
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "alert",
            "data": {
                "kind": kind.value,
                "severity": severity.value,
                "message": message,
                "entity": entity,
                "entity_id": entity_id,
                "ts": now.isoformat(),
            },
        },
    )
    # Not "message": that is a reserved LogRecord attribute, and passing it
    # through extra= raises KeyError inside Logger.makeRecord. Because every
    # alert goes through here, that one word took sweep_offline and
    # sweep_abandoned down on every scheduler tick, and slots stopped going
    # UNKNOWN when their node died. See tests/test_logging.py.
    log.info(
        "alert",
        extra={
            "kind": kind.value,
            "severity": severity.value,
            "alert_message": message,
        },
    )
