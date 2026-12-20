"""The settle delay of FR-10's scoring, and the simulator's ground-truth route's
token, without a database.

Ground truth stamped at the instant a bay changes (the Unity simulation's, or an
operator's tap as a car parks) is scored settle_s later, once the sensors have
caught up; 0, the default, keeps the rule for truth recorded once a change had
settled. tests/test_db_evaluation.py checks the numbers on spl_pytest.
"""

import asyncio
import inspect

import httpx
import pytest

from app.api.v1 import evaluation
from app.config import settings
from app.core.security import create_access_token
from app.db import get_session
from app.main import app

TOKEN = "g" * 64
PATH = "/api/internal/sim/ground_truth"
BODY = {"slot_code": "M1-01", "state": "occupied"}
#: Every handler that runs PAIRED_SQL.
PAIRED_HANDLERS = [evaluation.metrics, evaluation.threshold_sweep, evaluation.coverage]


@pytest.mark.parametrize("handler", PAIRED_HANDLERS, ids=lambda h: h.__name__)
def test_the_settle_delay_defaults_to_scoring_at_the_truths_own_time(handler):
    parameter = inspect.signature(handler).parameters.get("settle_s")
    assert parameter is not None, f"{handler.__name__} has no settle_s parameter"
    value = getattr(parameter.default, "default", parameter.default)
    assert value == 0, f"{handler.__name__} defaults to settle_s={value}"


@pytest.mark.parametrize("handler", PAIRED_HANDLERS, ids=lambda h: h.__name__)
def test_every_handler_that_runs_paired_sql_binds_the_settle_delay(handler):
    source = inspect.getsource(handler)
    assert "PAIRED_SQL" in source
    assert '"settle_s"' in source, f"{handler.__name__} runs PAIRED_SQL without binding settle_s"


def test_the_pairing_looks_settle_s_after_the_truth_and_the_latency_does_not():
    paired, latency = str(evaluation.PAIRED_SQL), str(evaluation.LATENCY_SQL)
    assert ":settle_s" in paired
    assert "settle" not in latency, "latency is measured from the truth's own time"


class NoDatabase:
    """A session the route must never reach: the token is checked first."""

    def __getattr__(self, name):
        raise AssertionError(f"the route touched the database ({name}) before the token check")


@pytest.fixture
def no_db():
    async def override():
        yield NoDatabase()

    app.dependency_overrides[get_session] = override
    yield
    app.dependency_overrides.pop(get_session, None)


def post(headers: dict[str, str] | None = None) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(PATH, json=BODY, headers=headers or {})

    return asyncio.run(send())


def test_without_a_configured_token_the_route_does_not_exist(monkeypatch, no_db):
    monkeypatch.setattr(settings, "sim_control_token", None)
    assert post({"Authorization": f"Bearer {TOKEN}"}).status_code == 404


def test_a_wrong_token_is_a_401(monkeypatch, no_db):
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    response = post({"Authorization": "Bearer wrong-token"})
    assert response.status_code == 401, response.text


@pytest.mark.parametrize("role", ["operator", "admin"])
def test_a_users_login_cannot_post_simulated_ground_truth(monkeypatch, no_db, role):
    """Only the simulator's token marks ground truth simulated: an operator's
    login, an admin's included, goes to /api/v1/evaluation/ground_truth."""
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    jwt = create_access_token(1, role, role)
    response = post({"Authorization": f"Bearer {jwt}"})
    assert response.status_code == 401, response.text


def test_the_route_is_not_in_the_openapi_document():
    assert PATH not in app.openapi()["paths"]
