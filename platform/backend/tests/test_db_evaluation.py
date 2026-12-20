"""FR-10's scoring against ground truth, on spl_pytest: the settle delay, and
who may mark ground truth simulated.

One bay, two lagging sensors, and two ground-truth rows stamped at the instant
the bay changed - what the Unity simulation posts, and what an operator tapping
a tablet as a car parks would post. On 2026-12-20 an acceptance run scored such
rows at their own instant and got camera 22.5 %, ultrasonic 22.1 %: every
sensor was scored on what it said before the change reached it. settle_s scores
them once both sensors have caught up, without moving the latency, which is
measured from the change.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import SlotState, Source, UserRole, uuid7
from sqlalchemy import select

from app.api.internal import SIM_GROUND_TRUTH_NODE
from app.config import settings
from app.db import WorkerSessionLocal
from app.models import SlotEvent
from app.services.slot_state import record_event

from .db_helpers import add_slot, add_zone, api, auth_headers

pytestmark = pytest.mark.db

TOKEN = "evaluation-test-token-0123456789abcdef"
SIM_HEADERS = {"Authorization": f"Bearer {TOKEN}"}
BAY = "M9-01"
T0 = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)
PARKED, LEFT = T0 + timedelta(seconds=60), T0 + timedelta(seconds=180)
#: How long after the change each sensor reports it: the 2026-12-20 run's medians.
LAG = {Source.CAMERA: 5.0, Source.ULTRASONIC: 4.0}
WINDOW = {
    "from": (T0 - timedelta(minutes=1)).isoformat(),
    "to": (T0 + timedelta(hours=1)).isoformat(),
}


@pytest.fixture(autouse=True)
def sim_token(monkeypatch) -> None:
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)


async def sensor(slot_id: int, source: Source, state: SlotState, at: datetime) -> None:
    occupied = state is SlotState.OCCUPIED
    async with WorkerSessionLocal() as db:
        await record_event(
            db, slot_id=slot_id, ts=at, source=source, state=state, event_id=uuid7(),
            fill_ratio=(0.8 if occupied else 0.1) if source is Source.CAMERA else None,
            distance_mm=(900 if occupied else 2200) if source is Source.ULTRASONIC else None,
            node_id=f"{source.value}-node", sim=True,
        )
        await db.commit()


async def lagging_bay() -> int:
    """Free at T0, a vehicle parks at PARKED and leaves at LEFT; each sensor
    follows LAG seconds behind. Returns the slot id."""
    slot_id = await add_slot(await add_zone("M9"), BAY)
    for source, lag in LAG.items():
        await sensor(slot_id, source, SlotState.FREE, T0)
        await sensor(slot_id, source, SlotState.OCCUPIED, PARKED + timedelta(seconds=lag))
        await sensor(slot_id, source, SlotState.FREE, LEFT + timedelta(seconds=lag))
    return slot_id


async def simulator_truth(client, state: SlotState, at: datetime):
    return await client.post(
        "/api/internal/sim/ground_truth",
        json={"slot_code": BAY, "state": state.value, "ts": at.isoformat()},
        headers=SIM_HEADERS,
    )


async def truth_rows() -> list[SlotEvent]:
    async with WorkerSessionLocal() as db:
        query = select(SlotEvent).where(SlotEvent.source == Source.GROUND_TRUTH)
        return list((await db.execute(query.order_by(SlotEvent.ts))).scalars())


def matrix(body: dict, source: str) -> tuple[int, int, int, int]:
    [row] = [m for m in body["metrics"] if m["source"] == source and m["period"] == "all"]
    c = row["confusion"]
    return c["true_positive"], c["false_positive"], c["true_negative"], c["false_negative"]


async def change_instant_truth(client) -> None:
    await lagging_bay()
    for state, at in ((SlotState.OCCUPIED, PARKED), (SlotState.FREE, LEFT)):
        response = await simulator_truth(client, state, at)
        assert response.status_code == 201, response.text


async def test_the_simulators_ground_truth_is_stored_simulated(fresh_db):
    async with api() as client:
        await change_instant_truth(client)
    rows = await truth_rows()
    assert [(r.state, r.sim, r.node_id) for r in rows] == [
        (SlotState.OCCUPIED, True, SIM_GROUND_TRUTH_NODE),
        (SlotState.FREE, True, SIM_GROUND_TRUTH_NODE),
    ]


async def test_an_operators_ground_truth_is_never_simulated_whatever_the_body_says(fresh_db):
    await add_slot(await add_zone("M9"), BAY)
    headers = await auth_headers(UserRole.OPERATOR)
    async with api() as client:
        response = await client.post(
            "/api/v1/evaluation/ground_truth",
            json={"slot_code": BAY, "state": "occupied", "ts": PARKED.isoformat(), "sim": True},
            headers=headers,
        )
    assert response.status_code == 201, response.text
    [row] = await truth_rows()
    assert (row.sim, row.node_id) == (False, "user:operator")


async def test_the_simulators_token_is_not_an_operator_login(fresh_db):
    await add_slot(await add_zone("M9"), BAY)
    async with api() as client:
        response = await client.post(
            "/api/v1/evaluation/ground_truth",
            json={"slot_code": BAY, "state": "occupied"},
            headers=SIM_HEADERS,
        )
    assert response.status_code == 401, response.text
    assert await truth_rows() == []


async def test_an_unknown_bay_is_a_404_on_the_simulators_route(fresh_db):
    async with api() as client:
        response = await simulator_truth(client, SlotState.OCCUPIED, PARKED)
    assert response.status_code == 404, response.text
    assert response.json()["detail"] == f"No slot with code {BAY}"


async def test_simulated_ground_truth_stays_out_of_the_default_comparison(fresh_db):
    headers = await auth_headers(UserRole.OPERATOR)
    async with api() as client:
        await change_instant_truth(client)
        body = (await client.get("/api/v1/evaluation/metrics",
                                 params={**WINDOW, "settle_s": 10}, headers=headers)).json()
    assert body["metrics"] == []


async def test_change_instant_truth_scored_at_its_instant_scores_the_lag_not_the_sensor(fresh_db):
    """The defect: at the change, both sensors still report the old state."""
    headers = await auth_headers(UserRole.OPERATOR)
    async with api() as client:
        await change_instant_truth(client)
        default = (await client.get("/api/v1/evaluation/metrics",
                                    params={**WINDOW, "include_sim": "true"},
                                    headers=headers)).json()
        zero = (await client.get("/api/v1/evaluation/metrics",
                                 params={**WINDOW, "include_sim": "true", "settle_s": 0},
                                 headers=headers)).json()
    assert matrix(default, "camera") == matrix(zero, "camera") == (0, 1, 0, 1)
    assert matrix(default, "ultrasonic") == matrix(zero, "ultrasonic") == (0, 1, 0, 1)


async def test_settled_scoring_scores_what_each_sensor_settled_on(fresh_db):
    headers = await auth_headers(UserRole.OPERATOR)
    async with api() as client:
        await change_instant_truth(client)
        body = (await client.get("/api/v1/evaluation/metrics",
                                 params={**WINDOW, "include_sim": "true", "settle_s": 10},
                                 headers=headers)).json()
    assert matrix(body, "camera") == (1, 0, 1, 0)
    assert matrix(body, "ultrasonic") == (1, 0, 1, 0)


async def test_the_settle_delay_does_not_move_the_latency(fresh_db):
    headers = await auth_headers(UserRole.OPERATOR)
    async with api() as client:
        await change_instant_truth(client)
        latencies = []
        for settle in (0, 10):
            body = (await client.get("/api/v1/evaluation/metrics",
                                     params={**WINDOW, "include_sim": "true", "settle_s": settle},
                                     headers=headers)).json()
            latencies.append({row["source"]: row["median_ms"] for row in body["latency"]})
    assert latencies[0] == latencies[1] == {"camera": 5000.0, "ultrasonic": 4000.0}


async def test_the_threshold_sweep_and_the_coverage_settle_too(fresh_db):
    headers = await auth_headers(UserRole.OPERATOR)
    async with api() as client:
        await change_instant_truth(client)
        best, paired = {}, {}
        for settle in (0, 10):
            params = {**WINDOW, "include_sim": "true", "settle_s": settle}
            sweep = (await client.get("/api/v1/evaluation/threshold_sweep", params=params,
                                      headers=headers)).json()
            best[settle] = max(point["accuracy"] for point in sweep)
            coverage = (await client.get("/api/v1/evaluation/coverage", params=params,
                                         headers=headers)).json()
            paired[settle] = coverage["paired_observations"]
    assert best == {0: 0.5, 10: 1.0}
    assert paired[0] == paired[10] == {"camera": 2, "ultrasonic": 2}


@pytest.mark.parametrize("settle", [-1, 301])
async def test_the_settle_delay_is_bounded(fresh_db, settle):
    headers = await auth_headers(UserRole.OPERATOR)
    async with api() as client:
        response = await client.get("/api/v1/evaluation/metrics",
                                    params={**WINDOW, "settle_s": settle}, headers=headers)
    assert response.status_code == 422, response.text
