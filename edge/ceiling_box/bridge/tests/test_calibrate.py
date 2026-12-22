"""Calibration from what the bridge has kept: references, the polygon, the sonar."""

from datetime import UTC, datetime, timedelta

import cv2
import numpy as np
import pytest

from box_bridge.camera import load_references
from box_bridge.store import Store
from tools import calibrate, scenes

NIGHT = datetime(2026, 12, 27, 23, 59, 50, tzinfo=UTC)
CONFIG = """\
height_mm: 2600
polygon: [[0.10, 0.15], [0.90, 0.15], [0.90, 0.95], [0.10, 0.95]]
data_dir: data
"""


@pytest.fixture
def box(tmp_path):
    """A calibration folder: its config, its data and the command."""

    class Box:
        path = tmp_path / "config.yaml"
        data = tmp_path / "data"
        references = data / "references"
        store = Store(data)

        def photos(self, images, start=NIGHT, every_s=2):
            """Photos as the bridge keeps them."""
            return [
                self.store.photo(
                    image if isinstance(image, bytes) else scenes.jpeg(image),
                    start + timedelta(seconds=every_s * n),
                )
                for n, image in enumerate(images)
            ]

        def reports(self, medians, start=NIGHT, every_s=2):
            for n, median in enumerate(medians):
                self.store.report(
                    start + timedelta(seconds=every_s * n),
                    seq=n, mode="demo", median_mm=median, valid_samples=5 if median else 0,
                    battery_mv=None, rssi=-50, uptime_s=n, fill_ratio=None, camera_reason=None,
                )

        def run(self, *args):
            return calibrate.main([*args, "--config", str(self.path)])

        def kept(self):
            return sorted(p.name for p in self.references.glob("*"))

    Box.path.write_text(CONFIG, encoding="utf-8")
    return Box()


def empties(count):
    return [scenes.empty(seed=n) for n in range(count)]


# --- references -------------------------------------------------------------------


def test_fewer_than_ten_photos_are_refused(box, capsys):
    box.photos(empties(9))
    assert box.run("references") == 2
    assert "9" in capsys.readouterr().err and not box.references.exists()


def test_the_newest_photos_are_copied(box, capsys):
    photos = box.photos(empties(13))  # over midnight, so over two folders
    assert box.run("references", "--count", "11") == 0
    copied = sorted(box.references.glob("*.jpg"))
    assert [p.read_bytes() for p in copied] == [p.read_bytes() for p in photos[2:]]
    assert all(p.exists() for p in photos)
    assert len(load_references(box.references)) == 11
    assert "11 photos" in capsys.readouterr().out


def test_photos_of_one_second_are_in_the_order_they_came(box):
    photos = box.photos(empties(12), every_s=0)  # ...-1.jpg to ...-12.jpg
    assert box.run("references", "--count", "10") == 0
    assert set(box.kept()) == {f"2026-12-27-{p.name}" for p in photos[2:]}


def test_unusable_photos_are_skipped_and_counted(box, capsys):
    bad = [scenes.dark(), scenes.dark(seed=1), scenes.covered(110, 3),
           np.full((480, 640), 250, np.uint8), scenes.jpeg(scenes.empty())[:400]]
    good = box.photos(empties(10))
    box.photos(bad, start=NIGHT + timedelta(minutes=1))
    assert box.run("references", "--count", "10") == 0
    assert [p.read_bytes() for p in sorted(box.references.glob("*"))] == [
        p.read_bytes() for p in good
    ]
    out = capsys.readouterr().out
    assert "skipped 5" in out
    for reason in ("2 too_dark", "1 blurred", "1 too_bright", "1 unreadable"):
        assert reason in out


def test_ten_photos_of_which_one_is_dark_are_too_few(box, capsys):
    box.photos([*empties(9), scenes.dark()])
    assert box.run("references") == 2
    err = capsys.readouterr().err
    assert "9" in err and "1 too_dark" in err and not box.references.exists()


def test_references_that_are_there_stay_unless_told(box, capsys):
    box.references.mkdir(parents=True)
    (box.references / "fake-empty-1.jpg").write_bytes(b"old")
    box.photos(empties(12))
    assert box.run("references") == 2
    assert box.kept() == ["fake-empty-1.jpg"] and "--replace" in capsys.readouterr().err


def test_replaced_references_are_moved_not_deleted(box, capsys):
    box.references.mkdir(parents=True)
    (box.references / "fake-empty-1.jpg").write_bytes(b"old")
    box.photos(empties(12))
    assert box.run("references", "--count", "10", "--replace") == 0
    assert len(box.kept()) == 10 and "fake-empty-1.jpg" not in box.kept()
    (moved,) = box.data.glob("references-*")
    assert (moved / "fake-empty-1.jpg").read_bytes() == b"old"
    assert str(moved) in capsys.readouterr().out


def test_nothing_is_moved_when_the_new_photos_are_too_few(box):
    box.references.mkdir(parents=True)
    (box.references / "a.jpg").write_bytes(b"old")
    box.photos(empties(3))
    assert box.run("references", "--replace") == 2
    assert box.kept() == ["a.jpg"] and not list(box.data.glob("references-*"))


def test_the_figures_of_the_references_are_shown(box, capsys):
    box.photos(empties(10))
    assert box.run("references", "--count", "10") == 0
    out = capsys.readouterr().out
    assert "brightness" in out and "sharpness" in out and "texture_share" in out
    assert "WARNING" not in out


def test_a_smooth_floor_is_warned_about_with_the_remedy(box, capsys):
    smooth = np.full((480, 640), 110, np.uint8)
    smooth[:, 300:340] = 220  # sharp enough, but one line is no texture for a bay
    box.photos([smooth] * 10)
    assert box.run("references", "--count", "10") == 0
    out = capsys.readouterr().out
    assert "WARNING" in out and "markings" in out and "without the camera" in out


# --- preview ----------------------------------------------------------------------


def preview(box):
    return cv2.imdecode(np.fromfile(box.data / "preview.jpg", np.uint8), cv2.IMREAD_COLOR)


@pytest.mark.parametrize("size", [(640, 480), (800, 600)])
def test_the_preview_has_the_photos_size(box, size):
    box.photos([cv2.resize(scenes.empty(), size)])
    assert box.run("preview") == 0
    assert preview(box).shape == (size[1], size[0], 3)


def red(image):
    """The pixels painted as changed."""
    blue, green, red = (image[..., n].astype(int) for n in range(3))
    return (red - np.maximum(blue, green) > 40).mean()


def test_the_preview_marks_what_changed_and_says_the_vote(box, capsys):
    box.photos(empties(10))
    assert box.run("references", "--count", "10") == 0
    assert box.run("preview") == 0
    before, out = red(preview(box)), capsys.readouterr().out
    assert "vote free" in out and "fill_ratio 0.0" in out
    box.photos([scenes.car(60)], start=NIGHT + timedelta(minutes=5))
    assert box.run("preview") == 0
    out = capsys.readouterr().out
    assert "vote occupied" in out and "brightness" in out and "sharpness" in out
    assert red(preview(box)) > before + 0.2


def test_the_preview_works_without_references(box, capsys):
    box.photos([scenes.empty()])
    assert box.run("preview") == 0
    out = capsys.readouterr().out
    assert "no references" in out and "brightness" in out
    assert red(preview(box)) < 0.01


def test_the_preview_of_a_covered_lens_says_so(box, capsys):
    box.photos([scenes.covered(110, 3)])
    assert box.run("preview") == 0
    assert "blurred" in capsys.readouterr().out


def test_the_preview_draws_the_polygon(box):
    photo = np.full((480, 640), 110, np.uint8)
    box.photos([photo])
    assert box.run("preview") == 0
    drawn = np.abs(preview(box).astype(int) - 110).max(axis=2) > 60
    # The top side of the polygon, away from the grid's lines and the scale's figures.
    assert drawn[68:77, 200:500].any(axis=0).mean() > 0.95


@pytest.mark.parametrize("photos", [[], [b"\xff\xd8 broken \xff\xd9"]], ids=["none", "unreadable"])
def test_a_preview_without_a_photo_says_why(box, capsys, photos):
    box.photos(photos)
    assert box.run("preview") == 2
    assert "photo" in capsys.readouterr().err and not (box.data / "preview.jpg").exists()


# --- sonar ------------------------------------------------------------------------


def test_the_sonar_error_is_the_median_of_the_last_twenty_reports(box, capsys):
    # 23:59:50 and every 2 s: the last twenty are in two files. The first ten are older.
    box.reports([900] * 10 + [1512] * 11 + [1490] * 9, start=NIGHT - timedelta(seconds=20))
    assert box.run("sonar", "--true-mm", "1500") == 0
    out = capsys.readouterr().out
    assert "20 reports" in out and "+12 mm" in out


def test_reports_without_an_echo_are_counted_and_left_out(box, capsys):
    box.reports([None] * 8 + [1530] * 12)
    assert box.run("sonar", "--true-mm", "1500") == 0
    out = capsys.readouterr().out
    assert "+30 mm" in out and "8 without an echo" in out


@pytest.mark.parametrize("medians, moved", [([1510] * 17 + [1150] * 3, True),
                                            ([1490, 1510] * 10, False)])
def test_a_target_that_moved_meanwhile_is_pointed_out(box, capsys, medians, moved):
    box.reports(medians)
    assert box.run("sonar", "--true-mm", "1500") == 0
    assert ("moved" in capsys.readouterr().out) == moved


@pytest.mark.parametrize("medians", [[], [None] * 20], ids=["no reports", "no echo"])
def test_a_sonar_without_a_distance_has_no_error_to_show(box, capsys, medians):
    box.reports(medians)
    assert box.run("sonar", "--true-mm", "1500") == 2
    assert "calibrate:" in capsys.readouterr().err


def test_a_wrong_config_is_named(tmp_path, capsys):
    assert calibrate.main(["preview", "--config", str(tmp_path / "none.yaml")]) == 2
    assert "none.yaml" in capsys.readouterr().err


def test_paths_are_shown_in_full(box, capsys, monkeypatch):
    box.photos([scenes.empty()])
    monkeypatch.chdir(box.path.parent)
    assert calibrate.main(["preview", "--config", "config.yaml"]) == 0
    assert str(box.data / "preview.jpg") in capsys.readouterr().out
