"""The Unity lot-data generator - plan 3, spec 2026-10-05 section 3.2.

Without sim/unity - the backend image ships none - every test skips."""

import importlib.util
from pathlib import Path

import pytest

from scripts import lot_geometry
from scripts.demo_fleet import FLEET
from scripts.gen_nodes import load_nodes

_PARENTS = Path(__file__).resolve().parents
GENERATOR = (
    _PARENTS[3] / "sim" / "unity" / "tools" / "generate_lot_data.py" if len(_PARENTS) > 3 else None
)
if GENERATOR is None or not GENERATOR.exists():
    pytest.skip("sim/unity is not in this tree", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("spl_generate_lot_data", GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = _load()


def test_the_committed_file_matches_the_sources():
    assert generator.OUTPUT.read_text(encoding="utf-8") == generator.render()


def test_the_scene_carries_the_current_mix():
    assert generator.scene_mix_drift() == []


def test_rendering_twice_gives_the_same_text():
    assert generator.render() == generator.render()


def test_every_bay_node_and_fleet_tag_reaches_the_simulation():
    text = generator.render()
    codes = [slot.code for zone in lot_geometry.ZONES for slot in lot_geometry.slots_for(zone)]
    assert len(codes) == 60
    for name in [*codes, *(node.id for node in load_nodes()), *(v.tag_uid for v in FLEET)]:
        assert f'"{name}"' in text, name


def test_no_truck_reaches_the_simulation():
    assert '"truck"' not in generator.render()
