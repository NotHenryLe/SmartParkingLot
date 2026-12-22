"""The camera branch, on synthetic photos of one bay."""

import cv2
import numpy as np
import pytest
from sp_schemas.enums import SlotState

from box_bridge import camera
from box_bridge.camera import CameraReading, ChangeDetector, load_references
from box_bridge.config import BridgeConfig
from tools import scenes

#: Their own sensor noise: a reference is never the very photo being judged.
REFS = [scenes.empty(gain, seed=1) for gain in (1.0, 0.6, 1.4)]


@pytest.fixture
def config():
    polygon = [(0.1, 0.15), (0.9, 0.15), (0.9, 0.95), (0.1, 0.95)]
    return BridgeConfig(height_mm=2600, polygon=polygon, data_dir="data")


@pytest.fixture
def detector(config):
    return ChangeDetector(REFS, config)


@pytest.mark.parametrize(
    "image",
    [
        scenes.empty(),
        scenes.empty(0.45),
        scenes.empty(1.6),
        scenes.empty(shadow=True),
        scenes.person(),
    ],
    ids=["usual", "dim", "bright", "shadow", "person"],
)
def test_empty_bay_and_a_passer_by_read_free(detector, image):
    r = detector.observe(scenes.jpeg(image))
    assert r.vote is SlotState.FREE and r.fill_ratio <= 0.15


@pytest.mark.parametrize("level", [25, 110, 210])  # black, the floor's grey, white
def test_a_car_reads_occupied(detector, level):
    r = detector.observe(scenes.jpeg(scenes.car(level)))
    assert r.vote is SlotState.OCCUPIED and r.fill_ratio >= 0.55


@pytest.mark.parametrize(
    "data, reason",
    [
        (scenes.jpeg(scenes.dark()), "too_dark"),
        (scenes.jpeg(np.full((480, 640), 250, np.uint8)), "too_bright"),
        (scenes.jpeg(np.full((480, 640), 90, np.uint8)), "blurred"),  # a covered lens
        (b"", "unreadable"),
        (b"not a jpeg", "unreadable"),
        (b"\xff\xd8 not a jpeg \xff\xd9", "unreadable"),  # only the markers are right
        (scenes.jpeg(scenes.empty())[:400], "unreadable"),  # cut off on the way
        (scenes.jpeg(scenes.empty())[:-2], "unreadable"),  # OpenCV would still decode it
    ],
    ids=["dark", "white", "covered", "nothing", "text", "markers", "cut", "no-end"],
)
def test_an_unusable_photo_says_unknown_and_why(detector, data, reason):
    assert detector.observe(data) == CameraReading(SlotState.UNKNOWN, None, reason)


@pytest.mark.parametrize("noise", [3, 6])
@pytest.mark.parametrize("level", [40, 90, 160])
def test_a_covered_lens_is_blurred_despite_sensor_noise(detector, level, noise):
    data = scenes.jpeg(scenes.covered(level, noise))
    assert detector.observe(data) == CameraReading(SlotState.UNKNOWN, None, "blurred")


def test_observe_judges_blur_by_the_public_sharpness(config):
    data = scenes.jpeg(scenes.empty())
    measured = camera.sharpness(cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE))
    for limit, reason in ((measured * 0.99, "ok"), (measured * 1.01, "blurred")):
        detector = ChangeDetector(REFS, config.model_copy(update={"min_sharpness": limit}))
        assert detector.observe(data).reason == reason


def test_the_reference_that_explains_the_photo_best_wins(config):
    detector = ChangeDetector([scenes.car(210), scenes.empty(seed=1)], config)
    assert detector.observe(scenes.jpeg(scenes.empty())).vote is SlotState.FREE


def test_the_usual_floor_has_texture_enough(detector):
    assert detector.texture_share > camera.MIN_TEXTURE_SHARE


@pytest.mark.parametrize("noise", [3, 6])
def test_sensor_noise_on_a_smooth_floor_is_not_texture(config, noise):
    # A covered lens and a floor without markings look the same: flat plus noise.
    refs = [scenes.covered(level, noise) for level in (110, 66, 154)]
    assert ChangeDetector(refs, config).texture_share < camera.MIN_TEXTURE_SHARE


def test_the_worst_reference_sets_the_texture_share(config):
    refs = [scenes.empty(), scenes.covered(110, 3)]
    assert ChangeDetector(refs, config).texture_share < camera.MIN_TEXTURE_SHARE


def test_a_header_claiming_a_huge_photo_is_unreadable(detector):
    data = bytearray(scenes.jpeg(scenes.empty()))
    size = data.index(b"\xff\xc0") + 5  # the frame header's height and width
    data[size : size + 4] = (60000).to_bytes(2, "big") * 2  # imdecode raises on this
    assert detector.observe(bytes(data)).reason == "unreadable"


@pytest.mark.parametrize(
    "ratio, vote, reason",
    [
        (0.25, SlotState.FREE, "ok"),
        (0.35, None, "dead_zone"),
        (0.45, SlotState.OCCUPIED, "ok"),
    ],
)
def test_the_dead_zone_abstains(detector, monkeypatch, ratio, vote, reason):
    monkeypatch.setattr(detector, "_fill_ratio", lambda image: ratio)
    assert detector.observe(scenes.jpeg(scenes.empty())) == CameraReading(vote, ratio, reason)


def test_change_outside_the_polygon_is_ignored(config):
    left = config.model_copy(update={"polygon": [(0, 0), (0.05, 0), (0.05, 1), (0, 1)]})
    # The car starts at x = 0.1.
    r = ChangeDetector(REFS, left).observe(scenes.jpeg(scenes.car(210)))
    assert r.vote is SlotState.FREE


def test_no_references_is_refused(config):
    with pytest.raises(ValueError, match="reference"):
        ChangeDetector([], config)


def test_a_polygon_too_small_to_judge_is_refused(config):
    speck = config.model_copy(update={"polygon": [(0, 0), (0.01, 0), (0, 0.01)]})
    with pytest.raises(ValueError, match="polygon"):
        ChangeDetector(REFS, speck)


def test_references_are_the_folder_s_jpegs_in_grey(tmp_path):
    folder = tmp_path / "ô đỗ"  # cv2.imread cannot open such a path on Windows
    folder.mkdir()
    (folder / "b.jpg").write_bytes(scenes.jpeg(np.full((480, 640), 200, np.uint8)))
    (folder / "a.jpg").write_bytes(scenes.jpeg(np.full((480, 640), 50, np.uint8)))
    (folder / "notes.txt").write_text("not a photo", encoding="utf-8")
    loaded = load_references(folder)
    assert [(image.shape, int(image.mean())) for image in loaded] == [
        ((480, 640), 50),
        ((480, 640), 200),
    ]


def test_no_folder_or_an_empty_one_has_no_references(tmp_path):
    assert load_references(tmp_path) == []
    assert load_references(tmp_path / "missing") == []


def test_a_broken_reference_is_named(tmp_path):
    (tmp_path / "half.jpg").write_bytes(scenes.jpeg(scenes.empty())[:400])
    with pytest.raises(ValueError, match="half.jpg"):
        load_references(tmp_path)


def test_a_scene_depends_only_on_its_arguments():
    first = scenes.empty()
    scenes.car(25)  # other photos taken in between change nothing
    assert np.array_equal(scenes.empty(), first)
    assert not np.array_equal(scenes.empty(seed=1), first)


def test_different_scenes_have_different_noise():
    a, b = scenes.covered(110, 3), scenes.covered(120, 3)
    assert not np.array_equal(a.astype(int) - 110, b.astype(int) - 120)


@pytest.mark.parametrize(
    "outside, limits", [(0, {"min_brightness": 90}), (255, {"max_brightness": 150})]
)
def test_brightness_is_measured_inside_the_polygon_only(config, outside, limits):
    # The whole photo's mean is beyond the limit; the bay's is well inside it.
    photo = scenes.empty()
    bay = np.zeros(photo.shape, bool)
    bay[72:456, 64:576] = True  # the fixture's polygon at 640x480
    photo[~bay] = outside
    detector = ChangeDetector(REFS, config.model_copy(update=limits))
    assert detector.observe(scenes.jpeg(photo)).reason == "ok"


# --- what the calibration tool sees -----------------------------------------------


@pytest.mark.parametrize(
    "image, fault",
    [(scenes.empty(), None), (scenes.dark(), "too_dark"), (scenes.covered(110, 3), "blurred")],
)
def test_a_photo_is_inspected_by_the_rules_the_votes_use(detector, config, image, fault):
    data = scenes.jpeg(image)
    seen = camera.inspect(data, camera.Bay(config), config)
    assert seen.fault == fault
    assert detector.observe(data).reason == (fault or "ok")
    assert seen.sharpness == camera.sharpness(seen.image)
    assert abs(seen.brightness - image[72:456, 64:576].mean()) < 1


def test_an_unreadable_photo_has_no_figures(config):
    seen = camera.inspect(b"not a jpeg", camera.Bay(config), config)
    assert seen == (None, None, None, "unreadable")


def test_the_changed_tiles_are_the_fill_ratio(detector, config):
    data = scenes.jpeg(scenes.car(210))
    bay = camera.Bay(config)
    changed = detector.changed_tiles(camera.inspect(data, bay, config).image)
    assert changed.shape == bay.tiles.shape == (15, 20)
    assert not changed[~bay.tiles].any()
    assert changed[bay.tiles].mean() == detector.observe(data).fill_ratio
