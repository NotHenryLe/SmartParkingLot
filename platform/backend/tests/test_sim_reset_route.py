"""POST /api/internal/sim/reset and its token - spec 2026-09-18 sections 3.1-3.2.

The token check and the route's wiring, with the database and the engine
stubbed: httpx's ASGI transport sends no lifespan events, so MQTT and the
scheduler never start, and get_session is overridden, so nothing connects to
PostgreSQL. The engine itself is checked by db_scenarios/sim_reset.py.
"""

import asyncio

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings, settings
from app.core.security import create_access_token
from app.db import get_session
from app.main import app
from app.models import AuditLog
from app.services import session_engine

TOKEN = "t" * 64
PATH = "/api/internal/sim/reset"


class FakeSession:
    """Just what the route and the stubbed engine touch: audit's add() and the
    engine's commit()."""

    def __init__(self) -> None:
        self.added: list = []
        self.commits = 0

    def add(self, row) -> None:
        self.added.append(row)

    async def commit(self) -> None:
        self.commits += 1


@pytest.fixture
def fake_db():
    db = FakeSession()

    async def override():
        yield db

    app.dependency_overrides[get_session] = override
    yield db
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture
def engine_calls(monkeypatch):
    calls: list = []

    async def retire(session, audit_step=None):
        calls.append(session)
        await audit_step({"abandoned": 1, "to_close": 3})
        await session.commit()
        return session_engine.SimRetirement(closed=3, abandoned=1, failed=0)

    monkeypatch.setattr(session_engine, "retire_sim_sessions", retire)
    return calls


def post(headers: dict[str, str] | None = None) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(PATH, headers=headers or {})

    return asyncio.run(send())


def test_without_a_configured_token_the_route_does_not_exist(monkeypatch, fake_db, engine_calls):
    monkeypatch.setattr(settings, "sim_control_token", None)
    response = post({"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 404, response.text
    assert engine_calls == []


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {"Authorization": "Bearer wrong-token"},
        {"Authorization": f"Basic {TOKEN}"},
        {"Authorization": TOKEN},
    ],
    ids=["no header", "wrong token", "basic scheme", "no scheme"],
)
def test_anything_but_the_token_is_a_401(monkeypatch, fake_db, engine_calls, headers):
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    response = post(headers)
    assert response.status_code == 401, response.text
    assert response.headers["www-authenticate"] == "Bearer"
    assert engine_calls == []


def test_a_users_jwt_is_refused_even_an_admins(monkeypatch, fake_db, engine_calls):
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    jwt = create_access_token(1, "admin", "admin")
    response = post({"Authorization": f"Bearer {jwt}"})
    assert response.status_code == 401, response.text
    assert engine_calls == []


def test_the_token_retires_and_writes_one_audit_row(monkeypatch, fake_db, engine_calls):
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    response = post({"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 200, response.text
    assert response.json() == {"closed": 3, "abandoned": 1, "failed": 0}
    assert engine_calls == [fake_db]
    [row] = fake_db.added
    assert isinstance(row, AuditLog)
    assert (row.user_id, row.action, row.entity, row.entity_id) == (
        None, "sim.reset", "session", None
    )
    assert row.detail == {"abandoned": 1, "to_close": 3}
    assert fake_db.commits == 1


def test_the_route_is_not_in_the_openapi_document():
    """The frontend's api.d.ts is generated from this document; an internal
    route must not change it."""
    assert PATH not in app.openapi()["paths"]


@pytest.mark.parametrize("value", [None, "", "   "])
def test_a_blank_token_means_unset(value):
    assert Settings(sim_control_token=value).sim_control_token is None


def test_a_short_token_stops_the_backend():
    with pytest.raises(ValidationError, match="SIM_CONTROL_TOKEN"):
        Settings(sim_control_token="too-short")


def test_a_long_token_is_kept():
    assert Settings(sim_control_token=TOKEN).sim_control_token == TOKEN


def test_a_31_character_token_is_refused():
    with pytest.raises(ValidationError, match="SIM_CONTROL_TOKEN"):
        Settings(sim_control_token="t" * 31)


def test_a_32_character_token_is_kept():
    assert Settings(sim_control_token="t" * 32).sim_control_token == "t" * 32


def test_each_reset_answers_with_its_own_counts_and_audit_row(monkeypatch, fake_db):
    """A second call is answered like the first. The engine is stubbed here; that
    a second retirement finds nothing is pinned by db_scenarios/sim_reset.py."""
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    counts = iter([
        session_engine.SimRetirement(closed=3, abandoned=1, failed=0),
        session_engine.SimRetirement(closed=0, abandoned=0, failed=0),
    ])
    details = iter([{"abandoned": 1, "to_close": 3}, {"abandoned": 0, "to_close": 0}])

    async def retire(session, audit_step=None):
        await audit_step(next(details))
        await session.commit()
        return next(counts)

    monkeypatch.setattr(session_engine, "retire_sim_sessions", retire)
    first = post({"Authorization": f"Bearer {TOKEN}"})
    second = post({"Authorization": f"Bearer {TOKEN}"})
    assert (first.status_code, second.status_code) == (200, 200), second.text
    assert second.json() == {"closed": 0, "abandoned": 0, "failed": 0}
    assert [row.detail for row in fake_db.added] == [
        {"abandoned": 1, "to_close": 3},
        {"abandoned": 0, "to_close": 0},
    ]
    assert fake_db.commits == 2
