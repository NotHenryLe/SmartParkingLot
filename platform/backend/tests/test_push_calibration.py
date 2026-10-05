"""push_calibration.py pushes sensor_geometry's polygons - plan 3, spec
2026-10-05 section 5.3. Without sim/unity - the backend image ships none - it skips."""

import importlib.util
from pathlib import Path

import pytest

from scripts import sensor_geometry
from scripts.lot_geometry import ZONES, slots_for

_PARENTS = Path(__file__).resolve().parents
TOOL = (
    _PARENTS[3] / "sim" / "unity" / "tools" / "push_calibration.py" if len(_PARENTS) > 3 else None
)
if TOOL is None or not TOOL.exists():
    pytest.skip("sim/unity is not in this tree", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("spl_push_calibration", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load()


def test_every_bay_is_pushed_through_its_own_camera():
    polygons = tool.polygons()
    assert len(polygons) == 60
    for zone in ZONES:
        rig = sensor_geometry.camera_rig(zone)
        for slot in slots_for(zone):
            assert polygons[slot.code] == sensor_geometry.bay_polygon(rig, slot), slot.code


def test_each_zone_points_at_its_snapshot_on_the_host():
    assert tool.camera_url(tool.DEFAULT_CAMERA_BASE, 3) == "http://host.docker.internal:8099/zone/3.jpg"


def test_save_refuses_to_overwrite_a_backup(tmp_path):
    """The backup may be the only copy of the live calibration it replaced (spec section 9.3)."""
    backup = tmp_path / "calibration-backup.json"
    backup.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError):
        tool.save("http://unused.invalid", "token", backup)
    assert backup.read_text(encoding="utf-8") == "{}"
