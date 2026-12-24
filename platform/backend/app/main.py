"""FastAPI application: routes, lifespan, and the background services."""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sp_schemas.api import HealthOut
from sqlalchemy import text

from .api import auth, errors, gate_captures, internal, public
from .api.v1 import (
    admin_misc,
    cards,
    evaluation,
    export,
    gates,
    lot_map,
    nodes,
    recognitions,
    sessions,
    slots,
    stats,
    vehicles,
    zones,
)
from .config import settings
from .core import bus
from .core.logging import configure_logging
from .core.mqtt import mqtt
from .db import SessionLocal, dispose_engines
from .services import availability, gate_capture, gate_taps, ingestor, scheduler
from .services.recognition_images import FOLDER as RECOGNITIONS_FOLDER
from .ws import admin as ws_admin
from .ws import board as ws_board

configure_logging(settings.log_level)
log = logging.getLogger(__name__)

STARTED_AT = time.monotonic()


@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks: list[asyncio.Task] = []

    mqtt.configure(ingestor.SUBSCRIPTIONS, ingestor.handle)
    await mqtt.start()
    scheduler.start(tasks)

    # Warm the availability snapshot so the very first board request is served
    # from Redis rather than an empty cache.
    try:
        async with SessionLocal() as session:
            await availability.refresh(session, publish_board=False)
    except Exception:
        log.warning("could not warm availability snapshot at startup", exc_info=True)

    try:
        async with SessionLocal() as session:
            refused = await gate_capture.gates_without_secret(session)
        if refused:
            log.warning(
                "gates are set to send photos, but GATE_CAPTURE_SECRET is not set: "
                "their photos are refused",
                extra={"gates": refused},
            )
    except Exception:
        log.warning("could not check the gates' photo settings at startup", exc_info=True)

    log.info("platform started", extra={"version": settings.version})
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await mqtt.stop()
        await gate_taps.stop()
        await bus.close_redis()
        await dispose_engines()
        log.info("platform stopped")


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description=(
        "Self-hosted IoT platform for the HCMUT smart parking-lot pilot: MQTT "
        "ingestion, dual-source slot monitoring, session lifecycle, and the "
        "camera-versus-ultrasonic comparison study."
    ),
    lifespan=lifespan,
)

# Spec 2026-09-26 section 5.2: a race answers 409 and a lock timeout 503.
errors.install(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (
    auth.router,
    public.router,
    internal.router,
    gate_captures.router,
    sessions.router,
    vehicles.router,
    zones.router,
    slots.router,
    lot_map.router,
    cards.router,
    gates.router,
    nodes.router,
    stats.router,
    evaluation.router,
    recognitions.router,
    export.router,
    admin_misc.router,
):
    app.include_router(router)

app.include_router(ws_board.router)
app.include_router(ws_admin.router)


class MediaFiles(StaticFiles):
    """The public media mount. Uploaded recognition photos are private: they are
    served only by the authenticated image endpoint, so this answers 404 for them."""

    def lookup_path(self, path: str):
        full_path, stat_result = super().lookup_path(path)
        if stat_result is not None:
            # Decide on the resolved file, not the string: "..", trailing dots or
            # spaces, 8.3 names and the like all end at the same real folder.
            private = os.path.normcase(
                os.path.realpath(os.path.join(self.directory, RECOGNITIONS_FOLDER))
            )
            resolved = os.path.normcase(os.path.realpath(full_path))
            if resolved == private or resolved.startswith(private + os.sep):
                return "", None
        return full_path, stat_result


media_path = Path(settings.media_dir)
media_path.mkdir(parents=True, exist_ok=True)
app.mount("/media", MediaFiles(directory=str(media_path)), name="media")


@app.get("/health", response_model=HealthOut, tags=["ops"])
async def health() -> HealthOut:
    """Liveness that names what is broken rather than only whether something is.

    Returns 200 even when a dependency is down: a health endpoint that refuses to
    answer during an outage is the one you most need to read during an outage.
    The individual booleans are what a monitor should alert on.
    """
    database = False
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
        database = True
    except Exception:
        log.warning("health: database unreachable", exc_info=True)

    redis_ok = await bus.ping()
    healthy = database and redis_ok and mqtt.connected

    return HealthOut(
        status="ok" if healthy else "degraded",
        version=settings.version,
        database=database,
        redis=redis_ok,
        mqtt=mqtt.connected,
        uptime_s=round(time.monotonic() - STARTED_AT, 1),
    )
