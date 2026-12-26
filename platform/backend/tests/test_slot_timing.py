"""How often a bay is read is written in five places: the two schemas, both simulators and doc 04.
NFR-1's five seconds rest on it, so they have to say the same. A zone node takes the schema's
value, which the platform sends it with its polygons, over the one it was built with."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sp_schemas import uuid7
from sp_schemas.api import ThresholdSettings
from sp_schemas.mqtt import ZoneConfig

_PARENTS = Path(__file__).resolve().parents
REPO = _PARENTS[3] if len(_PARENTS) > 3 else None

pytestmark = pytest.mark.skipif(
    REPO is None or not (REPO / "docs").is_dir(), reason="no docs/: not a source checkout"
)

TICK_S = 2.0


def found(path: str, pattern: str) -> float:
    matches = re.findall(pattern, (REPO / path).read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert len(matches) == 1, f"{path}: {len(matches)} matches of {pattern!r}"
    return float(matches[0])


def test_a_camera_reads_its_bays_every_two_seconds_everywhere():
    config = ZoneConfig(event_id=uuid7(), ts=datetime.now(UTC), zone_id=1)
    assert config.tick_interval_s == TICK_S
    assert ThresholdSettings().tick_interval_s == TICK_S
    assert found("platform/sim/mock_publisher.py", r"^TICK_S = ([\d.]+)$") == TICK_S
    sim_config = "sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs"
    assert found(sim_config, r"zoneTickS = ([\d.]+)f;") == TICK_S
    assert found("docs/04-slot-monitoring.md", r"^\| tick interval \| ([\d.]+) s \|") == TICK_S


def test_a_sonar_node_reads_its_ten_bays_within_one_camera_tick():
    sim_config = "sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs"
    pings = found(sim_config, r"sonarPingsPerSensor = (\d+);")
    apart = found(sim_config, r"sonarPingIntervalS = ([\d.]+)f;")
    assert 10 * pings * apart <= TICK_S
    assert found("docs/04-slot-monitoring.md", r"take (\d+) readings, 60 ms apart") == pings
