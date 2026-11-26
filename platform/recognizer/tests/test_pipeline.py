import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from sp_schemas.enums import VehicleClass, VehicleType, VehicleView
from sp_schemas.recognition import AnalyzeResult

from spl_recognizer.pipeline import (
    REQUIRED_ROLES,
    Detection,
    ImageError,
    Models,
    ModelsError,
    VehicleBox,
    analyze,
    body_type,
    merge_vehicles,
    owner_of,
    read_crop,
    view_of,
)

FIXTURES = Path(__file__).parent / "fixtures"
COMMITTED_MANIFEST = Path(__file__).resolve().parents[1] / "models" / "manifest.json"
#: (x1, y1, x2, y2) of the plate pasted on each fixture's canvas.
PLATE_RECT = {"2line": (40, 40, 331, 277), "1line": (40, 40, 491, 144)}


def _png_bytes(name: str) -> bytes:
    return (FIXTURES / f"synthetic_plate_{name}.png").read_bytes()


# --- Models.load ---------------------------------------------------------------


def test_models_load_refuses_a_missing_role(tmp_path):
    manifest = json.loads(COMMITTED_MANIFEST.read_text(encoding="utf-8"))
    del manifest["models"]["zero_shot_text"]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ModelsError, match="zero_shot_text"):
        Models.load(tmp_path)


def test_models_load_refuses_an_empty_manifest(tmp_path):
    (tmp_path / "manifest.json").write_text('{"schema_version": 1, "models": {}}', encoding="utf-8")
    with pytest.raises(ModelsError) as error:
        Models.load(tmp_path)
    for role in REQUIRED_ROLES:
        assert role in str(error.value)


def test_models_load_refuses_a_missing_manifest(tmp_path):
    with pytest.raises(ModelsError, match="manifest.json"):
        Models.load(tmp_path)


# --- merging and ownership -----------------------------------------------------


def test_merge_vehicles_keeps_one_box_per_vehicle():
    # IoU of these two boxes is 9500 / 10500 = 0.90.
    merged = merge_vehicles(
        [
            Detection((0, 0, 100, 100), 0.6, "truck"),
            Detection((5, 0, 105, 100), 0.8, "car"),
        ]
    )
    assert len(merged) == 1
    assert merged[0].label == "car"
    assert merged[0].score == 0.8
    assert merged[0].also_truck is True


def test_merge_vehicles_marks_also_truck_when_the_kept_box_is_a_truck():
    merged = merge_vehicles(
        [Detection((0, 0, 100, 100), 0.9, "truck"), Detection((0, 0, 100, 100), 0.5, "car")]
    )
    assert [(m.label, m.also_truck) for m in merged] == [("truck", True)]


def test_merge_vehicles_does_not_mark_a_plain_car():
    merged = merge_vehicles([Detection((0, 0, 100, 100), 0.9, "car")])
    assert merged[0].also_truck is False


def test_merge_vehicles_drops_other_labels_and_keeps_five_largest():
    dets = [
        # Separated cars of growing size: 10 + 10 * i px wide, so the two smallest go.
        Detection((i * 300, 0, i * 300 + 50 + 10 * i, 50 + 10 * i), 0.9, "car")
        for i in range(7)
    ]
    dets.append(Detection((0, 500, 900, 900), 0.99, "person"))
    merged = merge_vehicles(dets)
    assert len(merged) == 5
    assert all(m.label == "car" for m in merged)
    areas = [(m.box[2] - m.box[0]) * (m.box[3] - m.box[1]) * m.score for m in merged]
    assert areas == sorted(areas, reverse=True)
    assert merged[0].box[0] == 6 * 300
    assert min(m.box[0] for m in merged) == 2 * 300


def test_owner_of_uses_the_grown_box():
    vehicles = [VehicleBox((100, 100, 300, 300), 0.9, "car", False)]
    # The vehicle's grown box reaches 10 % / 2 = 5 % of its height (10 px) below it.
    assert owner_of((150, 280, 200, 308), vehicles) == 0  # sticks out 4 %
    assert owner_of((150, 280, 200, 340), vehicles) is None  # sticks out 20 %


def test_owner_of_takes_the_first_vehicle_in_order():
    vehicles = [
        VehicleBox((0, 0, 200, 200), 0.9, "car", False),
        VehicleBox((50, 50, 150, 150), 0.8, "car", False),
    ]
    assert owner_of((60, 60, 100, 100), vehicles) == 0


# --- body type and view --------------------------------------------------------

CLASSES = ["sedan", "suv_crossover", "hatchback", "pickup", "van_minibus"]


def _probs(**p: float) -> np.ndarray:
    rest = (1.0 - sum(p.values())) / (len(CLASSES) - len(p))
    return np.array([p.get(c, rest) for c in CLASSES])


def test_truck_rule():
    kind, conf, _ = body_type(_probs(pickup=0.90), CLASSES, 0.8548, "truck", 0.66)
    assert (kind, conf) == (VehicleType.PICKUP, pytest.approx(0.90))

    kind, conf, top3 = body_type(_probs(pickup=0.80), CLASSES, 0.8548, "truck", 0.66)
    assert (kind, conf) == (VehicleType.TRUCK, 0.66)
    assert top3[0].vehicle_type == VehicleType.PICKUP  # the top three are the head's

    kind, conf, _ = body_type(_probs(sedan=0.80), CLASSES, 0.855, "car", 0.9)
    assert kind == VehicleType.OTHER


def test_body_type_takes_the_top_class_above_the_threshold():
    kind, conf, top3 = body_type(_probs(suv_crossover=0.92), CLASSES, 0.8548, "car", 0.9)
    assert kind == VehicleType.SUV_CROSSOVER
    assert conf == pytest.approx(0.92)
    assert len(top3) == 3
    assert [s.p for s in top3] == sorted((s.p for s in top3), reverse=True)


def test_view_of_unknown_below_half():
    labels = ["front", "rear", "side"]
    view, p = view_of(np.array([4.0, 0.0, 0.0]), labels)
    assert view == VehicleView.FRONT and p > 0.9
    view, p = view_of(np.array([0.1, 0.0, 0.05]), labels)
    assert view == VehicleView.UNKNOWN and p < 0.5


# --- decoding ------------------------------------------------------------------


def test_analyze_refuses_bytes_that_are_not_an_image():
    with pytest.raises(ImageError):
        analyze(None, b"not an image")


# --- the models ----------------------------------------------------------------


@pytest.mark.models
@pytest.mark.parametrize(
    ("name", "norm"), [("2line", "59F123456"), ("1line", "51K12345")]
)
def test_read_crop_reads_the_synthetic_plates(models, name, norm):
    image = np.asarray(Image.open(FIXTURES / f"synthetic_plate_{name}.png").convert("RGB"))
    x1, y1, x2, y2 = PLATE_RECT[name]
    crop = np.ascontiguousarray(image[y1:y2, x1:x2, ::-1])
    read, chars, rows = read_crop(models, crop)
    assert read is not None
    assert read.norm == norm
    assert len(chars) == len(norm)
    assert sum(len(r) for r in rows) == len(norm)


@pytest.mark.models
def test_analyze_returns_a_complete_result(models):
    result = analyze(models, _png_bytes("2line"))
    assert isinstance(result, AnalyzeResult)
    assert result.image_width == 640 and result.image_height == 480
    assert result.working_scale == 1.0
    assert set(result.timings_ms) == {
        "decode", "vehicles", "plates", "ocr", "encoder", "colour", "total"
    }
    assert set(result.models) == set(REQUIRED_ROLES)
    assert result.models == models.versions
    # A bare plate on a white canvas: no vehicle, so any plate found stands alone.
    for plate in result.standalone_plates:
        assert plate.chars is not None
    for vehicle in result.vehicles:
        assert vehicle.vehicle_class in (VehicleClass.CAR, VehicleClass.MOTORBIKE)


@pytest.mark.models
def test_analyze_finds_the_standalone_plate_and_reads_it(models):
    result = analyze(models, _png_bytes("1line"))
    assert [p.norm for p in result.standalone_plates + [
        p for v in result.vehicles for p in v.plates]] == ["51K12345"]


@pytest.mark.models
def test_analyze_applies_exif_orientation(models):
    image = Image.open(FIXTURES / "synthetic_plate_2line.png").convert("RGB")
    exif = Image.Exif()
    exif[0x0112] = 6
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    result = analyze(models, buffer.getvalue())
    assert (result.image_width, result.image_height) == (480, 640)
