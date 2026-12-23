"""scripts.gate_camera switches a gate's camera on and off and prints its token (plan 5b),
against spl_pytest."""

import pytest
from sp_schemas import NodeKind
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import settings
from app.models.base import utcnow
from app.services.gate_capture import gate_token
from scripts import gate_camera, seed

from .db_helpers import IN, add_lanes, add_node, node_row
from .test_gate_token import SECRET

pytestmark = pytest.mark.db

PLAIN = {"direction": "entry", "accepts": "car"}
ZONE = ["0.1", "0.2", "0.9", "1"]


@pytest.fixture
async def gates(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "gate_capture_secret", SECRET)
    await add_lanes(map_label="kept")
    await add_node("gate-old", NodeKind.GATE, config=dict(PLAIN), retired_at=utcnow())
    await add_node("gate-bare", NodeKind.GATE)
    await add_node("zone-a", NodeKind.ZONE, config=dict(PLAIN))


async def config_of(node_id: str) -> dict | None:
    return (await node_row(node_id)).config


async def test_on_and_off_change_only_the_camera_settings(gates, capsys):
    plain = {**PLAIN, "map_label": "kept"}
    said = (
        f"{IN} now sends photos. Its MQTT gate events are dropped from now on. "
        "Stop the simulation first if it drives this gate.\n"
    )

    assert gate_camera.main(["on", IN, "--zone", *ZONE]) == 0
    assert capsys.readouterr().out == said
    assert await config_of(IN) == {
        **plain, "sends_images": True, "capture_zone": [0.1, 0.2, 0.9, 1.0]
    }

    assert gate_camera.main(["on", IN]) == 0
    assert capsys.readouterr().out == said
    assert await config_of(IN) == {**plain, "sends_images": True}

    assert gate_camera.main(["on", IN, "--zone", *ZONE]) == 0
    assert gate_camera.main(["off", IN]) == 0
    assert await config_of(IN) == {
        **plain, "sends_images": False, "capture_zone": [0.1, 0.2, 0.9, 1.0]
    }


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["on"],
        ["open", IN],
        ["on", IN, "extra"],
        ["off", IN, "--zone", *ZONE],
        ["token", IN, "extra"],
        ["on", "gate-nowhere"],
        ["off", "gate-nowhere"],
        ["token", "gate-nowhere"],
        ["on", "gate-old"],
        ["off", "gate-old"],
        ["token", "gate-old"],
        ["on", "zone-a"],
        ["off", "zone-a"],
        ["token", "zone-a"],
        ["on", "gate-bare"],
        ["on", IN, "--zone"],
        ["on", IN, "--zone", "0", "0", "1"],
        ["on", IN, "--zone", "0", "0", "1", "wide"],
        ["on", IN, "--zone", "0", "0", "2", "1"],
        ["on", IN, "--zone", "0.9", "0", "0.1", "1"],
        ["on", IN, "--zone", "0", "0", "nan", "1"],
    ],
    ids=" ".join,
)
async def test_a_refusal_is_one_line_and_changes_nothing(gates, capsys, caplog, argv):
    before = {node: await config_of(node) for node in (IN, "gate-old", "gate-bare", "zone-a")}

    assert gate_camera.main(argv) == 2

    out, err = capsys.readouterr()
    assert out == ""
    assert err.count("\n") == 1
    # A warning would be a second line on the terminal.
    assert caplog.records == []
    assert {node: await config_of(node) for node in before} == before


async def test_token_prints_only_the_gates_token(gates, capsys):
    assert gate_camera.main(["token", IN]) == 0
    assert capsys.readouterr() == (f"{gate_token(IN)}\n", "")


async def test_token_without_a_secret_is_refused(gates, monkeypatch, capsys):
    monkeypatch.setattr(settings, "gate_capture_secret", None)
    assert gate_camera.main(["token", IN]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert err == "GATE_CAPTURE_SECRET is not set\n"


async def test_seeding_the_site_again_keeps_the_camera(gates):
    assert gate_camera.main(["on", IN, "--zone", *ZONE]) == 0

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        seed.seed_site(session)
        session.commit()
    engine.dispose()

    config = await config_of(IN)
    assert config["sends_images"] is True
    assert config["capture_zone"] == [0.1, 0.2, 0.9, 1.0]
