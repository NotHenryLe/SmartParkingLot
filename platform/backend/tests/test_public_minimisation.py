"""The public endpoint must not be able to leak - FR-9.7, AD-6, doc 06 rule 9.

Checked structurally rather than by inspecting one response body: a test that
greps a sample payload for "plate" passes whenever the sample happens to have no
plate in it. These assertions fail if a future edit adds an identifying field to
the model, or wires an authenticated router into the public path.
"""

import asyncio
import inspect

import httpx
import pytest
from sp_schemas.api import (
    AvailabilityClass,
    AvailabilityZone,
    LotFeature,
    LotPlan,
    LotPlanGate,
    LotPlanSlot,
    LotPlanZone,
    PublicAvailability,
)
from sp_schemas.mqtt import BoardDisplay, BoardSlot, BoardZone

from app.api import public
from app.api.v1 import lot_map
from app.main import app

#: Anything that could identify a vehicle, a driver or a visit.
FORBIDDEN = {
    "plate", "plate_in", "plate_out", "plate_text", "plate_norm", "plate_conf",
    "card", "card_uid", "session", "session_id", "sessions", "vehicle",
    "vehicle_id", "vehicle_type", "image", "image_ref", "image_in_ref",
    "plate_crop_ref", "color_name", "color_hex", "fee", "duration_s",
    "entry_ts", "exit_ts", "node_id", "user", "username",
    # Plan 2b: registered tags and their owners (spec 2026-09-17 section 4.3).
    "owner_name", "owner_ref", "registered_card_uid", "registered_plate", "card_kind",
    # Plan 2c-4: what a session stores about its card (spec 2026-10-01 section 5).
    "tag_plate", "tag_mismatch",
}


def _fields(model) -> set[str]:
    return set(model.model_fields)


def test_public_availability_carries_only_counts_and_states():
    leaked = _fields(PublicAvailability) & FORBIDDEN
    assert not leaked, f"public payload exposes {sorted(leaked)}"
    assert _fields(PublicAvailability) == {
        "total", "free", "occupied", "unknown", "zones", "classes", "slots", "updated_at", "stale",
    }


def test_nested_models_are_also_minimal():
    assert not _fields(BoardZone) & FORBIDDEN
    assert not _fields(BoardSlot) & FORBIDDEN
    assert _fields(BoardSlot) == {"code", "state"}
    for model in (AvailabilityZone, AvailabilityClass):
        assert not _fields(model) & FORBIDDEN, model.__name__
    assert _fields(AvailabilityZone) == {
        "id", "name", "label", "accepts", "total", "free", "occupied", "unknown"
    }
    assert _fields(AvailabilityClass) == {"vehicle_class", "total", "free", "occupied", "unknown"}


def test_board_display_mqtt_payload_is_minimal_too():
    """The retained board topic is readable by the board's own credentials, so
    it is a second public surface and gets the same treatment."""
    assert not _fields(BoardDisplay) & FORBIDDEN


def test_public_router_has_exactly_the_two_read_only_routes():
    """A POST or a third resource here would be a new way to reach the data."""
    routes = [(r.path, sorted(r.methods - {"HEAD", "OPTIONS"})) for r in public.router.routes]
    assert routes == [
        ("/api/public/availability", ["GET"]), ("/api/public/lot-plan", ["GET"])
    ], routes


def test_lot_plan_payload_is_minimal():
    for model in (LotPlan, LotPlanZone, LotPlanSlot, LotPlanGate, LotFeature):
        assert not _fields(model) & FORBIDDEN, model.__name__
    assert _fields(LotPlanSlot) == {"code", "zone_id", "accepts", "map_polygon"}
    assert _fields(LotPlanGate) == {"label", "direction", "accepts", "map_xy"}
    # Pinned exactly, not only checked against FORBIDDEN: LotMapZone inherits
    # from LotPlanZone, so an admin-only field (camera_url, say) put on the
    # wrong class would otherwise reach the public plan with every test green.
    assert _fields(LotPlanZone) == {"id", "label", "accepts"}
    assert _fields(LotFeature) == {"kind", "label", "polygon"}


def test_public_module_cannot_reach_the_session_tables():
    """The strongest available guarantee short of a separate process: the module
    imports the availability service and nothing that knows about plates."""
    source = inspect.getsource(public)
    for forbidden_import in ("ParkingSession", "Vehicle", "Card", "Detection"):
        assert forbidden_import not in source, (
            f"public.py references {forbidden_import}; the public surface must "
            "not be able to reach identifying data at all"
        )


@pytest.mark.parametrize("path", ["/api/public/availability", "/api/public/lot-plan"])
def test_openapi_public_response_declares_no_identifying_field(path):
    """What the schema promises callers, not only what the code returns today."""
    document = app.openapi()
    response = document["paths"][path]["get"]["responses"]["200"]
    ref = response["content"]["application/json"]["schema"]["$ref"]
    schema = document["components"]["schemas"][ref.rsplit("/", 1)[-1]]
    assert not set(schema["properties"]) & FORBIDDEN


def _dependency_names(dependant) -> set[str]:
    """Every callable in a route's dependency tree, including nested ones.

    Walked recursively because an auth check is easy to hide one level down, in
    a dependency that itself depends on current_user.
    """
    names: set[str] = set()
    for sub in dependant.dependencies:
        if sub.call is not None:
            names.add(getattr(sub.call, "__name__", str(sub.call)))
        names |= _dependency_names(sub)
    return names


def test_public_route_has_no_auth_dependency():
    """FR-9.1 and AD-6: the board runs on a screen nobody logs into, and must
    keep working when the auth service does not.

    Inspects public.router directly rather than app.routes: this FastAPI version
    keeps included routers wrapped in app.routes, and a test that quietly finds
    nothing to check is worse than no test.
    """
    routes = list(public.router.routes)
    assert routes, "public availability route not registered"
    for route in routes:
        names = _dependency_names(route.dependant)
        assert "current_user" not in names, f"{route.path} requires authentication"
        assert not {n for n in names if n.startswith("_guard")}, (
            f"{route.path} is behind a role gate"
        )


def test_the_admin_lot_map_requires_login():
    """The admin plan is the public plan's twin with node ids and per-source
    state added, so it must stay behind current_user: no token, 401.

    The request never reaches the database: current_user refuses a missing
    token before the session is used, and httpx's ASGI transport sends no
    lifespan events, so MQTT and the scheduler never start."""
    routes = [r for r in lot_map.router.routes if r.path == "/api/v1/lot-map"]
    assert routes, "admin lot-map route not registered"
    for route in routes:
        assert "current_user" in _dependency_names(route.dependant)

    async def request_without_a_token() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/api/v1/lot-map")

    response = asyncio.run(request_without_a_token())
    assert response.status_code == 401, response.text
