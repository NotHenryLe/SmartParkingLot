"""Push calibration to the zone nodes - FR-5.2.

Saving a polygon in the dashboard must take effect on the running node without a
restart and without a redeploy. The mechanism is a retained MQTT config message:
retained, so a node that reboots picks up the current calibration immediately
instead of running blind until the next edit.
"""

import logging
from datetime import datetime, timezone

from sp_schemas.enums import PrimarySource
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import NodeCommand, SlotConfig, ZoneConfig
from sp_schemas import topics
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.mqtt import mqtt
from ..models import Slot, Zone

log = logging.getLogger(__name__)


async def publish_zone_config(session: AsyncSession, zone_id: int) -> bool:
    zone = await session.get(Zone, zone_id)
    if zone is None:
        return False

    slots = (
        await session.execute(
            select(Slot).where(Slot.zone_id == zone_id).order_by(Slot.code)
        )
    ).scalars().all()

    config = ZoneConfig(
        event_id=uuid7(),
        ts=datetime.now(timezone.utc),
        zone_id=zone_id,
        camera_url=zone.camera_url,
        slots=[
            SlotConfig(
                slot_id=slot.code,
                polygon=[tuple(point) for point in (slot.polygon or [])],
                primary_source=PrimarySource(slot.primary_source),
                sonar_node_id=slot.sonar_node_id,
                sonar_index=slot.sonar_index,
                is_active=slot.is_active,
            )
            for slot in slots
            # A slot with no polygon has nothing to send a camera node; it is
            # ultrasonic-only until someone draws one.
            if slot.polygon
        ],
    )
    ok = await mqtt.publish(topics.zone_config(zone_id), config, qos=1, retain=True)
    log.info(
        "zone config published",
        extra={"zone_id": zone_id, "slots": len(config.slots), "published": ok},
    )
    return ok


async def send_node_command(node_id: str, action: str, reason: str | None = None) -> bool:
    cmd = NodeCommand(
        event_id=uuid7(), ts=datetime.now(timezone.utc), action=action, reason=reason
    )
    return await mqtt.publish(topics.node_cmd(node_id), cmd, qos=1)
