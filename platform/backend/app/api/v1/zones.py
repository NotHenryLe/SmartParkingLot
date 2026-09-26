"""Zones and the live calibration frame - FR-8.5."""

import io
import logging

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from sp_schemas.api import ZoneCreate, ZoneOut, ZonePatch
from sqlalchemy import func, select

from ...models import Slot, Zone
from ...services.config_push import publish_zone_config
from ..deps import CurrentUser, DbSession, RequireOperator, audit, require_node

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/zones", tags=["zones"])


async def _with_counts(session, zones: list[Zone]) -> list[ZoneOut]:
    counts = dict(
        (
            await session.execute(
                select(Slot.zone_id, func.count()).group_by(Slot.zone_id)
            )
        ).all()
    )
    out = []
    for zone in zones:
        item = ZoneOut.model_validate(zone)
        item.slot_count = counts.get(zone.id, 0)
        out.append(item)
    return out


@router.get("", response_model=list[ZoneOut])
async def list_zones(session: DbSession, user: CurrentUser) -> list[ZoneOut]:
    zones = (await session.execute(select(Zone).order_by(Zone.name))).scalars().all()
    return await _with_counts(session, list(zones))


@router.post("", response_model=ZoneOut, status_code=status.HTTP_201_CREATED)
async def create_zone(
    body: ZoneCreate, session: DbSession, user: RequireOperator, request: Request
) -> ZoneOut:
    await require_node(session, body.node_id)
    zone = Zone(**body.model_dump())
    session.add(zone)
    await session.flush()
    await audit(session, user, "zone.create", "zone", zone.id, body.model_dump(), request)
    await session.commit()
    return ZoneOut.model_validate(zone)


@router.patch("/{zone_id}", response_model=ZoneOut)
async def patch_zone(
    zone_id: int,
    body: ZonePatch,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> ZoneOut:
    zone = await session.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
    changes = body.model_dump(exclude_unset=True)
    await require_node(session, changes.get("node_id"))
    for key, value in changes.items():
        setattr(zone, key, value)
    await audit(session, user, "zone.patch", "zone", zone_id, changes, request)
    await session.commit()
    await publish_zone_config(session, zone_id)
    return ZoneOut.model_validate(zone)


@router.get(
    "/{zone_id}/frame",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def zone_frame(zone_id: int, session: DbSession, user: CurrentUser) -> Response:
    """The canvas background for the calibration editor.

    Proxied from the camera's snapshot URL so the browser never needs a route to
    the camera itself (AD-1: no video leaves the edge network). With no camera
    configured - the usual case before hardware arrives - a labelled placeholder
    is returned so the editor is still usable against the simulator.
    """
    zone = await session.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")

    if zone.camera_url and zone.camera_url.startswith(("http://", "https://")):
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(zone.camera_url)
                response.raise_for_status()
                return Response(
                    content=response.content,
                    media_type=response.headers.get("content-type", "image/jpeg"),
                    headers={"Cache-Control": "no-store"},
                )
        except Exception as exc:
            # A dead camera must not break the editor; the operator still needs
            # to see and adjust the polygons they already drew.
            log.warning(
                "camera snapshot failed, serving placeholder",
                extra={"zone_id": zone_id, "error": str(exc)},
            )

    return Response(
        content=_placeholder(zone.name),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


def _placeholder(zone_name: str) -> bytes:
    from PIL import Image, ImageDraw

    width, height = 1280, 720
    image = Image.new("RGB", (width, height), (24, 28, 36))
    draw = ImageDraw.Draw(image)
    for x in range(0, width, 80):
        draw.line([(x, 0), (x, height)], fill=(38, 44, 56))
    for y in range(0, height, 80):
        draw.line([(0, y), (width, y)], fill=(38, 44, 56))
    draw.text((32, 32), f"No camera configured for zone: {zone_name}", fill=(148, 163, 184))
    draw.text(
        (32, 56),
        "Polygons drawn here still save, and apply to the node when one connects.",
        fill=(100, 116, 139),
    )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=80)
    return buffer.getvalue()
