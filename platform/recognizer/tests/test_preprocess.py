"""The detectors' and the image encoder's input recipes and output decoding, from a model's
recorded `input` alone, worked out by hand. The comparisons with the libraries the models were made
with (Ultralytics, open-image-models, transformers) need those libraries, so they stay in the ml
workspace (ml/tests/test_export.py); these need only NumPy, OpenCV and Pillow."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from spl_recognizer.preprocess import encoder_pixels, letterbox, nms_detections, plate_detections

MANIFEST = Path(__file__).resolve().parents[1] / "models" / "manifest.json"
PAD = 114 / 255


def detector_input(size: int, scaleup: bool = True) -> dict:
    """A YOLO detector's recorded `input`, the fields the recipe reads."""
    return {
        "name": "images",
        "letterbox": {
            "height": size,
            "width": size,
            "pad_value": 114,
            "interpolation": "cv2.INTER_LINEAR",
            "scaleup": scaleup,
        },
        "divide_by": 255.0,
    }


#: The image encoder's recorded `input` (SigLIP 2's image processor), the fields the recipe reads.
ENCODER_INPUT = {
    "name": "pixel_values",
    "resize": {"height": 224, "width": 224, "library": "Pillow", "resample": "BILINEAR"},
    "rescale_factor": 0.00392156862745098,
    "mean": [0.5, 0.5, 0.5],
    "std": [0.5, 0.5, 0.5],
}


def noise(shape: tuple[int, int], seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 256, (*shape, 3), dtype=np.uint8)


def as_tensor(bgr: np.ndarray) -> np.ndarray:
    """A BGR image as RGB, CHW, float32 / 255."""
    return bgr[..., ::-1].transpose(2, 0, 1).astype(np.float32) / 255


def test_letterbox_scales_to_fit_and_pads_above_and_below_with_grey():
    bgr = noise((100, 400))  # r = min(320 / 100, 320 / 400) = 0.8: 320 x 80, 120 rows each side
    box = letterbox(bgr, detector_input(320))
    assert box.tensor.shape == (1, 3, 320, 320) and box.tensor.dtype == np.float32
    assert (box.ratio, box.left, box.top, box.dw, box.dh) == (0.8, 0, 120, 0.0, 120.0)
    tensor = box.tensor[0]
    assert (tensor[:, :120] == np.float32(PAD)).all() and (tensor[:, 200:] == np.float32(PAD)).all()
    resized = cv2.resize(bgr, (320, 80), interpolation=cv2.INTER_LINEAR)
    np.testing.assert_array_equal(tensor[:, 120:200], as_tensor(resized))


def test_letterbox_puts_the_odd_padding_row_below_and_keeps_the_half_unrounded():
    bgr = noise((100, 330))  # r = 320 / 330: 320 x 97, dh = 111.5: 111 rows above, 112 below
    box = letterbox(bgr, detector_input(320))
    assert (box.top, box.dh) == (111, 111.5)
    rows = box.tensor[0, 0, :, 0]
    assert rows[110] == np.float32(PAD) and rows[208] == np.float32(PAD)
    resized = cv2.resize(bgr, (320, 97), interpolation=cv2.INTER_LINEAR)
    np.testing.assert_array_equal(box.tensor[0, :, 111:208], as_tensor(resized))


def test_letterbox_scales_a_small_image_up_unless_the_input_says_not_to():
    bgr = noise((37, 91))
    assert letterbox(bgr, detector_input(320)).ratio == pytest.approx(320 / 91)
    box = letterbox(bgr, detector_input(320, scaleup=False))
    assert (box.ratio, box.left, box.top) == (1.0, 114, 141)  # (320 - 91) / 2, (320 - 37) / 2
    np.testing.assert_array_equal(box.tensor[0, :, 141:178, 114:205], as_tensor(bgr))


def test_letterbox_leaves_an_image_of_the_input_size_as_it_is():
    bgr = noise((320, 320))
    box = letterbox(bgr, detector_input(320))
    assert (box.ratio, box.left, box.top) == (1.0, 0, 0)
    np.testing.assert_array_equal(box.tensor[0], as_tensor(bgr))


def test_nms_rows_drop_the_zero_padding_and_map_back_clipped_to_the_frame():
    bgr = noise((100, 400))  # ratio 0.8, 120 rows of padding above
    box = letterbox(bgr, detector_input(320))
    output = np.zeros((1, 300, 6), np.float32)
    output[0, 0] = [40, 130, 80, 170, 0.9, 3]
    output[0, 1] = [-8, 110, 330, 210, 0.5, 1]  # spills past the frame on every side
    found = nms_detections(output, box, bgr.shape)
    assert found.dtype == np.float32
    np.testing.assert_allclose(
        found, [[50, 12.5, 100, 62.5, 0.9, 3], [0, 0, 400, 100, 0.5, 1]], atol=1e-5
    )
    assert nms_detections(np.zeros((1, 300, 6), np.float32), box, bgr.shape).shape == (0, 6)


def test_plate_rows_keep_the_threshold_and_map_back_by_the_unrounded_half_padding():
    bgr = noise((480, 1000))  # ratio 0.64: 640 x 307, dh = 166.5
    box = letterbox(bgr, detector_input(640))
    assert (box.ratio, box.dw, box.dh) == (0.64, 0.0, 166.5)
    output = np.array(
        [  # batch index, x1, y1, x2, y2, class, score
            [0, 100, 300, 200, 340, 0, 0.8],
            [0, 10, 10, 20, 20, 0, 0.1],  # under the threshold: dropped
            [0, 5, 170, 60, 470, 0, 0.25],  # at it: kept
            [0, -6.4, 100, 64, 200, 0, 0.9],  # above the frame: not clipped
        ],
        np.float32,
    )
    found = plate_detections(output, box, score_min=0.25)
    expected = [  # x1, y1, x2, y2, score, class
        [156.25, 208.59375, 312.5, 271.09375, 0.8, 0],
        [7.8125, 5.46875, 93.75, 474.21875, 0.25, 0],
        [-10, -103.90625, 100, 52.34375, 0.9, 0],
    ]
    np.testing.assert_allclose(found, expected, rtol=1e-6, atol=1e-4)


def test_encoder_pixels_are_rgb_chw_scaled_to_minus_one_to_one():
    rgb = np.zeros((224, 224, 3), np.uint8)
    rgb[..., 0], rgb[..., 1], rgb[..., 2] = 255, 0, 128
    pixels = encoder_pixels(Image.fromarray(rgb), ENCODER_INPUT)
    assert pixels.shape == (3, 224, 224) and pixels.dtype == np.float32
    np.testing.assert_allclose(pixels[:, 0, 0], [1.0, -1.0, 128 / 127.5 - 1], atol=1e-6)
    assert pixels.flags["C_CONTIGUOUS"]


def test_encoder_pixels_resize_with_pillows_bilinear_filter_not_opencvs():
    image = Image.fromarray(noise((3000, 4000), seed=1))
    pixels = encoder_pixels(image, ENCODER_INPUT)
    small = image.resize((224, 224), resample=Image.Resampling.BILINEAR)
    np.testing.assert_array_equal(pixels, encoder_pixels(small, ENCODER_INPUT))
    by_opencv = cv2.resize(np.asarray(image), (224, 224), interpolation=cv2.INTER_LINEAR)
    assert not np.allclose(pixels, encoder_pixels(Image.fromarray(by_opencv), ENCODER_INPUT))


def test_a_recipe_the_code_does_not_know_is_refused():
    with pytest.raises(KeyError):
        encoder_pixels(Image.new("RGB", (8, 8)), {**ENCODER_INPUT, "resize": {
            **ENCODER_INPUT["resize"], "resample": "BICUBIC"}})  # fmt: skip
    spec = detector_input(320)
    spec["letterbox"]["interpolation"] = "cv2.INTER_AREA"
    with pytest.raises(KeyError):
        letterbox(noise((100, 400)), spec)


def test_the_committed_manifest_records_every_field_the_recipes_read():
    if not MANIFEST.is_file():
        pytest.skip(f"no {MANIFEST.name}")
    models = json.loads(MANIFEST.read_text(encoding="utf-8"))["models"]
    bgr = noise((48, 96))
    for role in ("vehicle_detector", "plate_detector", "char_detector"):
        spec = models[role]["input"]
        size = spec["letterbox"]["height"]
        assert letterbox(bgr, spec).tensor.shape == (1, 3, size, size), role
    spec = models["image_encoder"]["input"]
    pixels = encoder_pixels(Image.fromarray(bgr[..., ::-1]), spec)
    assert pixels.shape == (3, spec["resize"]["height"], spec["resize"]["width"])
