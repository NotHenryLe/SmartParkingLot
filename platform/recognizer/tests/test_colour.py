import numpy as np
import pytest
from sp_schemas.enums import ColorName, VehicleClass

from spl_recognizer.colour import colour_roi, name_colour, read_colour, white_balance


@pytest.mark.parametrize("hsv, name", [
    ((0, 0.0, 0.10), ColorName.BLACK), ((0, 0.05, 0.90), ColorName.WHITE),
    ((0, 0.05, 0.70), ColorName.SILVER), ((0, 0.05, 0.40), ColorName.GREY),
    ((5, 0.8, 0.8), ColorName.RED), ((350, 0.8, 0.8), ColorName.RED),
    ((300, 0.8, 0.8), ColorName.RED),
    ((30, 0.8, 0.8), ColorName.ORANGE), ((30, 0.8, 0.4), ColorName.BROWN_BEIGE),
    ((30, 0.25, 0.8), ColorName.BROWN_BEIGE), ((60, 0.8, 0.8), ColorName.YELLOW),
    ((120, 0.8, 0.6), ColorName.GREEN), ((220, 0.8, 0.6), ColorName.BLUE),
])
def test_name_colour(hsv, name):
    assert name_colour(*hsv) == name


def test_red_car_on_grey_background_reads_red():
    img = np.full((400, 600, 3), 128, np.uint8)
    img[100:300, 150:450] = (30, 30, 200)                       # BGR red body
    r = read_colour(img, (150, 100, 450, 300), "front", VehicleClass.CAR)
    assert r.name == ColorName.RED and r.conf > 0.8


def test_blue_cast_white_car_reads_white_after_white_balance():
    img = np.full((400, 600, 3), (255, 225, 225), np.uint8)     # bluish everywhere
    assert read_colour(img, (100, 50, 500, 350), "front", VehicleClass.CAR).name == ColorName.WHITE


def test_near_black_paint_is_black():
    img = np.full((300, 300, 3), 8, np.uint8)
    assert read_colour(img, (0, 0, 300, 300), "rear", VehicleClass.CAR).name == ColorName.BLACK


#: BGR. Glass under an open sky, as measured on the photos that read "blue" and were not.
SKY_IN_GLASS = (190, 160, 110)


def car_with_windows(body, box=(100, 40, 500, 360)):
    """A car from the front or the rear: glass between 12 % and 42 % of the box, paint below."""
    img = np.full((400, 600, 3), 128, np.uint8)
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    img[y1:y2, x1:x2] = body
    img[y1 + round(0.12 * h) : y1 + round(0.42 * h), x1 + round(0.1 * w) : x2 - round(0.1 * w)] = (
        SKY_IN_GLASS
    )
    return img, box


@pytest.mark.parametrize("view", ["front", "rear"])
@pytest.mark.parametrize("body, name", [
    ((235, 235, 235), ColorName.WHITE), ((25, 25, 25), ColorName.BLACK),
    ((30, 30, 200), ColorName.RED), ((70, 110, 135), ColorName.BROWN_BEIGE),
])
def test_the_sky_in_the_windows_is_not_the_cars_colour(view, body, name):
    img, box = car_with_windows(body)
    r = read_colour(img, box, view, VehicleClass.CAR)
    assert r.name == name and r.conf > 0.8


@pytest.mark.parametrize("view", ["front", "rear"])
def test_a_blue_car_still_reads_blue(view):
    img, box = car_with_windows((170, 70, 25))
    assert read_colour(img, box, view, VehicleClass.CAR).name == ColorName.BLUE


@pytest.mark.parametrize("paint", [248, 255])
def test_white_paint_in_the_sun_is_not_dropped_as_glare(paint):
    img, box = car_with_windows((paint, paint, paint))
    img[190:260, 180:285] = (45, 45, 45)                        # the grille: under half of the ROI
    r = read_colour(img, box, "front", VehicleClass.CAR)
    assert r.name == ColorName.WHITE and r.conf > 0.5


def test_a_spot_of_glare_does_not_make_a_dark_car_white():
    img, box = car_with_windows((25, 25, 25))
    img[190:220, 300:400] = 255
    assert read_colour(img, box, "front", VehicleClass.CAR).name == ColorName.BLACK


@pytest.mark.parametrize("view, roi", [
    ("front", (20, 90, 80, 140)), ("rear", (20, 90, 80, 140)),   # below the glass
    ("side", (20, 50, 80, 110)), ("unknown", (20, 50, 80, 110)),
])
def test_car_roi_per_view(view, roi):
    assert colour_roi((0, 0, 100, 200), view, VehicleClass.CAR) == roi


@pytest.mark.parametrize("view", ["front", "rear"])
def test_plate_region_is_masked_out(view):
    img, box = car_with_windows((30, 30, 200))
    img[190:260, 190:410] = (170, 70, 25)                       # a blue plate, most of the ROI
    assert read_colour(img, box, view, VehicleClass.CAR).name != ColorName.RED
    r = read_colour(img, box, view, VehicleClass.CAR, plate_box=(190, 190, 410, 260))
    assert r.name == ColorName.RED


def test_motorbike_roi_is_below_the_rider():
    assert colour_roi((0, 0, 100, 200), "rear", VehicleClass.MOTORBIKE) == (20, 110, 80, 170)


def test_grayscale_and_bgra_inputs_are_accepted():
    gray = np.full((200, 200), 240, np.uint8)
    bgra = np.dstack([np.full((200, 200, 3), 240, np.uint8), np.full((200, 200), 255, np.uint8)])
    for img in (gray, bgra):
        assert read_colour(img, (0, 0, 200, 200), "front", VehicleClass.CAR).name == ColorName.WHITE


def test_empty_roi_gives_other():
    img = np.full((100, 100, 3), 128, np.uint8)
    r = read_colour(img, (500, 500, 600, 600), "front", VehicleClass.CAR)
    assert (r.name, r.hex, r.conf) == (ColorName.OTHER, "#808080", 0.0)


def test_hex_is_rrggbb_of_the_centre():
    img = np.full((400, 600, 3), 128, np.uint8)
    img[100:300, 150:450] = (30, 30, 200)
    hex_ = read_colour(img, (150, 100, 450, 300), "front", VehicleClass.CAR).hex
    assert len(hex_) == 7 and hex_[0] == "#"
    r, g, b = (int(hex_[i : i + 2], 16) for i in (1, 3, 5))
    assert r > g and r > b                                      # RGB order, not BGR


def test_one_pixel_roi_does_not_crash():
    img = np.full((100, 100, 3), (30, 30, 200), np.uint8)
    r = read_colour(img, (0, 0, 3, 3), "front", VehicleClass.CAR)
    assert r.conf == 1.0


def test_roi_partly_outside_the_image_is_clipped():
    img = np.full((100, 100, 3), (30, 30, 200), np.uint8)
    r = read_colour(img, (50, -50, 250, 150), "front", VehicleClass.CAR)
    assert 0.0 < r.conf <= 1.0


def test_roi_with_fewer_than_50_pixels_uses_them_all():
    img = np.full((100, 100, 3), 8, np.uint8)
    r = read_colour(img, (0, 0, 20, 20), "front", VehicleClass.CAR)
    assert r.name == ColorName.BLACK


def test_float_boxes_from_a_detector_are_accepted():
    # The detectors' boxes are float32; the plate box is rounded as the vehicle box is.
    img = np.full((400, 600, 3), (30, 30, 200), np.uint8)
    img[130:220, 200:400] = 255
    box = np.array([0.4, 0.2, 599.6, 399.7], np.float32)
    plate = np.array([199.6, 129.6, 400.4, 220.3], np.float32)
    r = read_colour(img, tuple(box), "front", VehicleClass.CAR, plate_box=tuple(plate))
    assert r.name == ColorName.RED
    assert r == read_colour(img, (0, 0, 600, 400), "front", VehicleClass.CAR,
                            plate_box=(200, 130, 400, 220))


def test_plate_box_outside_the_roi_is_ignored():
    img = np.full((400, 600, 3), 128, np.uint8)
    img[180:280, 0:600] = (30, 30, 200)
    r = read_colour(img, (0, 0, 600, 400), "front", VehicleClass.CAR, plate_box=(10, 380, 40, 399))
    assert r.name == ColorName.RED and r.conf > 0.8


def test_white_balance_matches_the_direct_formula():
    rng = np.random.default_rng(1)
    img = rng.integers(0, 256, (20, 30, 3), dtype=np.uint8)
    f = img.astype(np.float64)
    norms = np.mean(f**6, axis=(0, 1)) ** (1 / 6)
    expected = np.clip(f * (norms.mean() / norms), 0, 255).round().astype(np.uint8)
    assert np.array_equal(white_balance(img), expected)
