"""GET and POST /api/v1/settings/fee_quote refuse a naive time with a 422 -
spec 2026-09-24 section 6.2 (foundation follow-up: no HTTP-level test).

compute_fee raises ValueError for a time with no zone, and both routes answer
it as the client's error, never a 500. Through the ASGI app, with the user, the
database and the active policy stubbed: no lifespan runs, so nothing connects.
"""

import asyncio

import httpx
import pytest
from sp_schemas import FeeMode, UserRole

from app.api import deps
from app.api.v1 import admin_misc
from app.db import get_session
from app.main import app
from app.models import FeePolicy, User

PATH = "/api/v1/settings/fee_quote"
ENTRY = "2026-09-24T08:00:00+07:00"
EXIT = "2026-09-24T09:00:00+07:00"
NAIVE_ENTRY = "2026-09-24T08:00:00"
NAIVE_EXIT = "2026-09-24T09:00:00"
DRAFT = {"name": "Draft", "mode": "flat", "flat_fee": 2_000}


@pytest.fixture(autouse=True)
def signed_in(monkeypatch):
    """A viewer is enough: both routes need only a signed-in user."""

    async def no_database():
        yield None

    async def motorbike_policy(session, vehicle_class=None):
        return FeePolicy(
            id=1, name="Motorbike", mode=FeeMode.FLAT, flat_fee=2_000, currency="VND",
            is_active=True,
        )

    app.dependency_overrides[get_session] = no_database
    app.dependency_overrides[deps.current_user] = lambda: User(
        id=1, username="viewer", password_hash="x", role=UserRole.VIEWER
    )
    monkeypatch.setattr(admin_misc, "get_active_policy", motorbike_policy)
    yield
    app.dependency_overrides.pop(get_session, None)
    app.dependency_overrides.pop(deps.current_user, None)


def send(method: str, **kwargs) -> httpx.Response:
    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, PATH, **kwargs)

    return asyncio.run(go())


def test_a_quote_between_two_aware_times_is_answered():
    response = send("GET", params={"entry_ts": ENTRY, "exit_ts": EXIT})
    assert response.status_code == 200, response.text
    assert (response.json()["fee"], response.json()["policy_id"]) == (2_000, 1)


@pytest.mark.parametrize(
    ("entry_ts", "exit_ts", "field"),
    [(ENTRY, NAIVE_EXIT, "exit_ts"), (NAIVE_ENTRY, NAIVE_EXIT, "entry_ts")],
    ids=["naive exit", "both naive"],
)
def test_a_quote_with_a_naive_time_is_a_422(entry_ts, exit_ts, field):
    response = send("GET", params={"entry_ts": entry_ts, "exit_ts": exit_ts})
    assert response.status_code == 422, response.text
    # compute_fee's own message, not FastAPI's validation list: the refusal
    # came from the tariff, as the route intends.
    assert response.json()["detail"].startswith(f"{field} is a naive datetime")


def test_a_draft_quote_between_two_aware_times_is_answered():
    response = send("POST", json={"policy": DRAFT, "entry_ts": ENTRY, "exit_ts": EXIT})
    assert response.status_code == 200, response.text
    assert (response.json()["fee"], response.json()["policy_id"]) == (2_000, None)


def test_a_draft_quote_with_a_naive_time_is_a_422():
    response = send("POST", json={"policy": DRAFT, "entry_ts": ENTRY, "exit_ts": NAIVE_EXIT})
    assert response.status_code == 422, response.text
    assert response.json()["detail"].startswith("exit_ts is a naive datetime")
