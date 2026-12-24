import base64
import csv
import io
import json
import shutil
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import ExifTags, Image
from sp_schemas.enums import ColorName, PlateBgClass, VehicleClass, VehicleType, VehicleView
from sp_schemas.recognition import (
    AnalyzeResult,
    PlateAnalysis,
    RecognitionSettings,
    VehicleAnalysis,
)

from spl_ml.datasets import gate_pairs
from spl_ml.datasets.body_type import MAX_DISTANCE, perceptual_hash
from spl_ml.datasets.gate_pairs import (
    COLUMNS,
    Vehicle,
    main,
    own_vehicles,
    pairs_of,
    read_list,
    vtid2_vehicles,
)
from spl_ml.eval import gate_pairs as measure
from spl_ml.eval import report
from spl_ml.eval.gate_pairs import Look, Outcome, choose, half, look, may_hold, outcome, tally
from spl_ml.metrics import wilson_interval
from spl_recognizer.pipeline import ImageError, ModelsError

CAR, MOTO = VehicleClass.CAR, VehicleClass.MOTORBIKE


def vehicle(name: str, model: str | None = None, vehicle_class=CAR) -> Vehicle:
    return Vehicle(name, vehicle_class, f"{name}/1.jpg", f"{name}/2.jpg", model)


def touch(root: Path, *names: str) -> None:
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"")


def test_pairs_put_each_entry_photo_against_every_exit_photo_of_its_class():
    rows = pairs_of([vehicle("a"), vehicle("b"), vehicle("m", vehicle_class=MOTO)])
    cars = [r for r in rows if r["vehicle_class"] == "car"]
    assert [(r["photo_a"], r["photo_b"]) for r in cars] == [
        ("a/1.jpg", "a/2.jpg"),
        ("a/1.jpg", "b/2.jpg"),
        ("b/1.jpg", "a/2.jpg"),
        ("b/1.jpg", "b/2.jpg"),
    ]
    assert [r["vehicle_a"] == r["vehicle_b"] for r in cars] == [True, False, False, True]
    assert len(rows) == 5 and set(rows[0]) == set(COLUMNS)


def test_same_model_is_marked_only_when_both_are_known():
    rows = pairs_of(
        [
            vehicle("a", "vision red"),
            vehicle("b", "Vision Red "),
            vehicle("c", "wave"),
            vehicle("d"),
        ]
    )
    marked = {(r["vehicle_a"], r["vehicle_b"]): r["same_model"] for r in rows}
    assert (marked["a", "b"], marked["a", "c"], marked["a", "d"], marked["a", "a"]) == (
        "1",
        "0",
        "",
        "",
    )


def test_own_vehicles_says_what_it_left_out(tmp_path):
    touch(
        tmp_path / "raw" / "gate_pairs",
        "motorbike/xe đỏ 01/b.jpg",
        "motorbike/xe đỏ 01/a.JPG",
        "motorbike/one/1.jpg",
        "motorbike/iphone/1.heic",
        "motorbike/iphone/2.heic",
        "truck/x/1.jpg",
        "car/three/1.jpg",
        "car/three/2.jpg",
        "car/three/3.jpg",
    )
    vehicles, left_out = own_vehicles(tmp_path)
    assert {(v.vehicle_class, v.name, v.entry) for v in vehicles} == {
        (MOTO, "xe đỏ 01", "raw/gate_pairs/motorbike/xe đỏ 01/a.JPG"),
        (CAR, "three", "raw/gate_pairs/car/three/1.jpg"),
    }
    assert left_out == [
        "car/three/3.jpg: only the first two photos of a vehicle are used",
        "motorbike/iphone/1.heic: not a .jpg, .jpeg or .png; save it as JPEG",
        "motorbike/iphone/2.heic: not a .jpg, .jpeg or .png; save it as JPEG",
        "motorbike/iphone: needs two photos, has 0",
        "motorbike/one: needs two photos, has 1",
        "truck: not a vehicle class, expected car or motorbike",
    ]


def shot(path: Path, seed: int, **save) -> Path:
    """A picture of its own for each seed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    noise = np.random.default_rng(seed).integers(0, 255, (12, 16, 3), "uint8")
    Image.fromarray(noise).resize((320, 240), Image.Resampling.BICUBIC).save(path, **save)
    return path


def test_a_copy_of_the_first_photo_is_not_the_second_one(tmp_path):
    """A phone's edited copy and a browser's second download come before the other photo."""
    red = tmp_path / "raw" / "gate_pairs" / "motorbike" / "red"
    first = shot(red / "IMG_1234.JPG", 1)
    shutil.copy(first, red / "IMG_1234 (1).JPG")
    shot(red / "IMG_1234-smaller.jpg", 1, quality=40)
    shot(red / "IMG_1300.JPG", 2)
    shot(red / "IMG_1400.JPG", 3)
    vehicles, left_out = own_vehicles(tmp_path)
    # "IMG_1234 (1)" comes first by name, so it is the entry photo and the original its copy.
    assert [(Path(v.entry).name, Path(v.exit).name) for v in vehicles] == [
        ("IMG_1234 (1).JPG", "IMG_1300.JPG")
    ]
    assert left_out == [
        "motorbike/red/IMG_1234-smaller.jpg: nearly the same picture as IMG_1234 (1).JPG",
        "motorbike/red/IMG_1234.JPG: nearly the same picture as IMG_1234 (1).JPG",
        "motorbike/red/IMG_1400.JPG: only the first two photos of a vehicle are used",
    ]


def test_a_copy_that_was_saved_upright_is_a_copy(tmp_path):
    """A phone held upright saves the picture lying down and says how to turn it. An edited copy
    is often saved upright, with nothing to turn."""
    red = tmp_path / "raw" / "gate_pairs" / "motorbike" / "red"
    upright = shot(red / "IMG_1-edited.jpg", 1)
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6  # turn it a quarter to the right to see it upright
    with Image.open(upright) as image:
        image.transpose(Image.Transpose.ROTATE_90).save(red / "IMG_1.jpg", exif=exif)
    shot(red / "IMG_2.jpg", 2)
    lying = perceptual_hash(red / "IMG_1.jpg")
    assert (lying ^ perceptual_hash(upright)).bit_count() > MAX_DISTANCE
    [v], left_out = own_vehicles(tmp_path)
    assert (Path(v.entry).name, Path(v.exit).name) == ("IMG_1-edited.jpg", "IMG_2.jpg")
    assert left_out == ["motorbike/red/IMG_1.jpg: nearly the same picture as IMG_1-edited.jpg"]


def test_a_vehicle_with_only_copies_has_one_photo(tmp_path, capsys):
    one = tmp_path / "raw" / "gate_pairs" / "car" / "one"
    shutil.copy(shot(one / "1.jpg", 1), one / "2.jpg")
    assert own_vehicles(tmp_path) == (
        [],
        [
            "car/one/2.jpg: nearly the same picture as 1.jpg",
            "car/one: needs two photos, has 1",
        ],
    )
    assert main(["own", "--data", str(tmp_path)]) == 2
    assert "left out: car/one/2.jpg" in capsys.readouterr().out


@pytest.mark.parametrize(("bits", "used"), [(4, "3.jpg"), (5, "2.jpg")])
def test_pictures_more_than_four_bits_apart_are_two_photos(tmp_path, monkeypatch, bits, used):
    """The bound of the VTID2 list."""
    touch(tmp_path / "raw" / "gate_pairs" / "car" / "x", "1.jpg", "2.jpg", "3.jpg")
    hashes = {"1.jpg": 0, "2.jpg": (1 << bits) - 1, "3.jpg": 0xFFFF}
    monkeypatch.setattr(gate_pairs, "_upright_hash", lambda path: hashes[path.name])
    [x], _ = own_vehicles(tmp_path)
    assert Path(x.exit).name == used


@pytest.mark.parametrize("broken", ["1.jpg", "2.jpg"])
def test_a_photo_that_cannot_be_opened_does_not_stop_the_own_list(tmp_path, broken):
    """It stays in the list. The measuring tool says so when it opens it."""
    x = tmp_path / "raw" / "gate_pairs" / "car" / "x"
    shot(x / "1.jpg", 1)
    shot(x / "2.jpg", 2)
    (x / broken).write_bytes(b"not a picture")
    vehicles, left_out = own_vehicles(tmp_path)
    assert [(Path(v.entry).name, Path(v.exit).name) for v in vehicles] == [("1.jpg", "2.jpg")]
    assert left_out == []


def test_a_photo_outside_a_vehicle_folder_is_named(tmp_path):
    touch(
        tmp_path / "raw" / "gate_pairs",
        "motorbike/IMG_1.jpg",
        "IMG_2.jpg",
        "motorbike/red/1.jpg",
        "motorbike/red/2.jpg",
        "motorbike/red/desktop.ini",
    )
    vehicles, left_out = own_vehicles(tmp_path)
    assert [v.name for v in vehicles] == ["red"]
    assert left_out == [
        "IMG_2.jpg: put it in a folder of its vehicle, inside car or motorbike",
        "motorbike/IMG_1.jpg: put it in a folder of its vehicle, inside car or motorbike",
    ]


def test_models_csv_names_the_models(tmp_path):
    root = tmp_path / "raw" / "gate_pairs"
    touch(root, "motorbike/đỏ/1.jpg", "motorbike/đỏ/2.jpg", "car/x/1.jpg", "car/x/2.jpg")
    (root / "models.csv").write_text(
        "vehicle_class,vehicle,model\nmotorbike,đỏ,vision red\ncar,ghost,wave\n",
        encoding="utf-8-sig",  # what Excel writes
    )
    vehicles, left_out = own_vehicles(tmp_path)
    assert {v.name: v.model for v in vehicles} == {"đỏ": "vision red", "x": None}
    assert left_out == ["models.csv: car/ghost: there is no such vehicle"]


def test_a_name_the_console_cannot_show_does_not_stop_the_list(tmp_path, monkeypatch):
    touch(
        tmp_path / "raw" / "gate_pairs",
        "motorbike/xe đỏ của Hoàng/1.jpg",
        "motorbike/good/1.jpg",
        "motorbike/good/2.jpg",
    )
    # A redirected or piped output on Windows.
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    assert main(["own", "--data", str(tmp_path)]) == 0
    assert (tmp_path / "gate_pairs" / "own.csv").is_file()
    out.flush()
    assert "motorbike/xe đỏ của Hoàng: needs two photos" in out.buffer.getvalue().decode("utf-8")


def test_a_folder_inside_a_vehicle_folder_is_not_called_a_bad_photo(tmp_path):
    touch(
        tmp_path / "raw" / "gate_pairs",
        "car/x/1.jpg",
        "car/x/2.jpg",
        "car/x/night/3.jpg",
    )
    vehicles, left_out = own_vehicles(tmp_path)
    assert [v.name for v in vehicles] == ["x"]
    assert left_out == ["car/x/night: a folder; put the photos directly in the vehicle's folder"]


def test_models_csv_is_found_whatever_the_case_of_its_name(tmp_path):
    root = tmp_path / "raw" / "gate_pairs"
    touch(root, "car/x/1.jpg", "car/x/2.jpg")
    (root / "Models.csv").write_text("vehicle_class,vehicle,model\ncar,x,wave\n", encoding="utf-8")
    vehicles, left_out = own_vehicles(tmp_path)
    assert [v.model for v in vehicles] == ["wave"]
    assert left_out == []


def test_blank_rows_of_models_csv_are_skipped(tmp_path):
    root = tmp_path / "raw" / "gate_pairs"
    touch(root, "car/x/1.jpg", "car/x/2.jpg")
    (root / "models.csv").write_text(
        "vehicle_class,vehicle,model\ncar,x,wave\n,,\n\ncar,,\n", encoding="utf-8"
    )
    vehicles, left_out = own_vehicles(tmp_path)
    assert [v.model for v in vehicles] == ["wave"]
    assert left_out == []


def test_the_class_is_accepted_in_any_case(tmp_path):
    root = tmp_path / "raw" / "gate_pairs"
    touch(root, "Motorbike/x/1.jpg", "Motorbike/x/2.jpg")
    (root / "models.csv").write_text(
        "vehicle_class,vehicle,model\nMOTORBIKE,x,wave\n", encoding="utf-8"
    )
    vehicles, left_out = own_vehicles(tmp_path)
    assert [(v.vehicle_class, v.model, v.entry) for v in vehicles] == [
        (MOTO, "wave", "raw/gate_pairs/Motorbike/x/1.jpg")
    ]
    assert left_out == []


def test_models_csv_with_other_columns_is_a_message(tmp_path, capsys):
    root = tmp_path / "raw" / "gate_pairs"
    touch(root, "car/x/1.jpg", "car/x/2.jpg")
    (root / "models.csv").write_text("class;name;model\n", encoding="utf-8")
    assert main(["own", "--data", str(tmp_path)]) == 2
    assert "vehicle_class,vehicle,model" in capsys.readouterr().err
    assert not (tmp_path / "gate_pairs").exists()


def test_the_own_command_writes_the_list_and_what_it_is(tmp_path):
    touch(
        tmp_path / "raw" / "gate_pairs",
        "motorbike/a/1.jpg",
        "motorbike/a/2.jpg",
        "motorbike/b/1.jpg",
        "motorbike/b/2.jpg",
    )
    assert main(["own", "--data", str(tmp_path)]) == 0
    with (tmp_path / "gate_pairs" / "own.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert tuple(reader.fieldnames) == COLUMNS and len(rows) == 4
    about = json.loads((tmp_path / "gate_pairs" / "own.json").read_text(encoding="utf-8"))
    assert set(about) == {"source", "licence", "gate_set", "same_by", "limits", "vehicles"}
    assert about["gate_set"] is True and about["vehicles"] == {"motorbike": 2}
    pairs, read = read_list(tmp_path / "gate_pairs" / "own.csv")
    assert [(p.vehicle_a, p.vehicle_b, p.same) for p in pairs] == [
        ("a", "a", True),
        ("a", "b", False),
        ("b", "a", False),
        ("b", "b", True),
    ]
    assert read["gate_set"] is True and read["limits"] == []


def test_an_empty_folder_is_a_message_and_not_an_empty_list(tmp_path, capsys):
    assert main(["own", "--data", str(tmp_path)]) == 2
    assert "raw/gate_pairs" in capsys.readouterr().err
    assert not (tmp_path / "gate_pairs").exists()


# --- VTID2 -----------------------------------------------------------------------------------

#: Each photo's hash, given: PHOTO_1 and PHOTO_2 are 1 bit apart, and so on.
HASHES = {
    "Seden/PHOTO_1.jpg": 0x0,
    "Seden/PHOTO_2.jpg": 0x1,  # 1 bit from PHOTO_1
    "Seden/PHOTO_3.jpg": 0x3,  # near both, which are used
    "Seden/PHOTO_4.jpg": 0xFF00,  # an exact copy is not a second photo
    "Seden/PHOTO_5.jpg": 0xFF00,
    "Seden/PHOTO_10.jpg": 0xFF0F,  # 4 bits from PHOTO_4
    "Seden/PHOTO_11.jpg": 0xFF0000,
    "Seden/PHOTO_12.jpg": 0xFF001F,  # 5 bits: too far
    "SUV/PHOTO_6.jpg": 0xFF00000000,
    "SUV/PHOTO_7.jpg": 0xFF00000003,
    "SUV/PHOTO_20.jpg": 0xFF000000000000,
    "Seden/PHOTO_21.jpg": 0xFF000000000001,  # near, but in another folder
    "Other/PHOTO_8.jpg": 0xAAAA000000000000,
    "Other/PHOTO_9.jpg": 0xAAAA000000000001,
}


@pytest.fixture
def vtid2_data(tmp_path, monkeypatch):
    raw = tmp_path / "raw" / "vtid2"
    for name in HASHES:
        (raw / name).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8)).save(raw / name)
    monkeypatch.setattr(
        gate_pairs, "perceptual_hash", lambda path: HASHES[path.relative_to(raw).as_posix()]
    )
    return tmp_path


def names(vehicles: list[Vehicle]) -> list[tuple[str, str]]:
    return [
        (v.entry.removeprefix("raw/vtid2/"), v.exit.removeprefix("raw/vtid2/")) for v in vehicles
    ]


def test_vtid2_pairs_are_near_pictures_of_one_folder(vtid2_data):
    vehicles = vtid2_vehicles(vtid2_data)
    assert names(vehicles) == [
        ("Seden/PHOTO_1.jpg", "Seden/PHOTO_2.jpg"),
        ("Seden/PHOTO_4.jpg", "Seden/PHOTO_10.jpg"),
        ("SUV/PHOTO_6.jpg", "SUV/PHOTO_7.jpg"),
    ]
    assert {v.vehicle_class for v in vehicles} == {CAR}
    assert len({v.name for v in vehicles}) == len(vehicles)
    assert vtid2_vehicles(vtid2_data) == vehicles
    assert vtid2_vehicles(vtid2_data, limit=2) == vehicles[:2]


def test_a_pair_seen_to_be_two_cars_is_skipped(vtid2_data, monkeypatch):
    monkeypatch.setattr(
        gate_pairs, "TWO_CARS", frozenset({("Seden/PHOTO_1.jpg", "Seden/PHOTO_2.jpg")})
    )
    # PHOTO_1 is still free for another photo of its car.
    assert names(vtid2_vehicles(vtid2_data))[0] == ("Seden/PHOTO_1.jpg", "Seden/PHOTO_3.jpg")


def test_a_car_seen_to_be_listed_already_is_not_a_second_vehicle(vtid2_data, monkeypatch):
    monkeypatch.setattr(gate_pairs, "SAME_CAR", frozenset({"Seden/PHOTO_4.jpg"}))
    # Nor is a photo that looks nearly the same as it, so PHOTO_5 and PHOTO_10 go too.
    assert names(vtid2_vehicles(vtid2_data)) == [
        ("Seden/PHOTO_1.jpg", "Seden/PHOTO_2.jpg"),
        ("SUV/PHOTO_6.jpg", "SUV/PHOTO_7.jpg"),
    ]


def test_the_vtid2_command_says_these_are_not_gate_photos(vtid2_data):
    assert main(["vtid2", "--data", str(vtid2_data)]) == 0
    about = json.loads((vtid2_data / "gate_pairs" / "vtid2.json").read_text(encoding="utf-8"))
    assert about["gate_set"] is False and about["vehicles"] == {"car": 3}
    assert "CC BY 4.0" in about["licence"]
    limits = "\n".join(about["limits"])
    assert "trained on part of these photos" in limits
    assert "17 cars were left out" in limits
    assert "another colour for about one in five" in limits
    assert "blue" not in limits  # fixed on 2026-12-24: it was the sky in the windows
    assert "plates are blurred" in limits
    # The tool prints each as one item of a list.
    assert all(limit.endswith(".") and "\n" not in limit for limit in about["limits"])


def test_vtid2_that_is_not_on_the_disk_is_not_downloaded(tmp_path, capsys):
    assert main(["vtid2", "--data", str(tmp_path)]) == 2
    assert "step 5 of ml/README.md" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


# --- the measuring tool (spl_ml.eval.gate_pairs) ---------------------------------------------


def unit(cosine: float) -> list[float]:
    """A unit vector whose cosine with unit(1.0) is `cosine`."""
    return [cosine, (1.0 - cosine**2) ** 0.5]


def seen(cosine: float = 1.0, **overrides) -> Look:
    """What the tool keeps of a photo of a white sedan; `overrides` are VehicleAnalysis fields."""
    fields = dict(
        box=(0.0, 0.0, 400.0, 300.0),
        det_conf=0.95,
        vehicle_class=CAR,
        detector_label="car",
        also_truck=False,
        vehicle_type=VehicleType.SEDAN,
        type_conf=0.97,
        type_top3=[],
        color=ColorName.WHITE,
        color_hex="#ffffff",
        color_conf=0.8,
        view=VehicleView.REAR,
        view_conf=0.9,
        truncated=False,
        area_frac=0.3,
        plates=[],
    )
    return Look(VehicleAnalysis(**(fields | overrides)), unit(cosine), True, False)


def motorbike(cosine: float) -> Look:
    return seen(cosine, vehicle_class=MOTO, detector_label="motorcycle", vehicle_type=None)


WHITE_SEDAN = seen()
HALF_LIKE_IT = seen(0.80)
BLACK_SUV = seen(0.0, color=ColorName.BLACK, vehicle_type=VehicleType.SUV_CROSSOVER)
MOTO_A, UNLIKE_MOTO = motorbike(1.0), motorbike(0.0)
NO_VEHICLE = Look(None, None, False, False)
OFF_VEHICLE = Look(None, None, True, True)


def test_outcome_is_what_the_barrier_would_do():
    s = RecognitionSettings()
    assert outcome(WHITE_SEDAN, WHITE_SEDAN, s) is Outcome.PASSED
    assert outcome(WHITE_SEDAN, BLACK_SUV, s) is Outcome.HELD
    assert outcome(WHITE_SEDAN, HALF_LIKE_IT, s) is Outcome.WARNED  # same colour and type
    assert outcome(WHITE_SEDAN, NO_VEHICLE, s) is Outcome.NOT_COMPARED


def test_a_motorbike_is_held_for_its_look_only_with_the_setting_on():
    off, on = RecognitionSettings(), RecognitionSettings(motorbike_similarity_hold=True)
    assert outcome(MOTO_A, UNLIKE_MOTO, off) is Outcome.WARNED
    assert outcome(MOTO_A, UNLIKE_MOTO, on) is Outcome.HELD


def test_tally_counts_every_outcome_with_its_interval():
    t = tally([Outcome.HELD] + [Outcome.PASSED] * 9)
    assert (t["n"], t["held"]["k"], t["held"]["share"]) == (10, 1, 0.1)
    assert t["held"]["ci"] == pytest.approx(wilson_interval(1, 10))
    nothing = {o.value: {"k": 0, "share": None, "ci": (0.0, 1.0)} for o in Outcome}
    assert tally([]) == {"n": 0, **nothing}


@pytest.mark.parametrize(
    ("n", "held", "gate_set", "may", "why"),
    [
        (130, 0, True, True, "0 of 130 held wrongly; the interval ends at 2.9 %."),
        (130, 1, True, False, "1 of 130 held wrongly; the interval ends at 4.2 %, above 3 %."),
        (129, 0, True, False, "129 pairs of the same vehicle; 130 are needed."),
        (500, 0, False, False, "These are not gate photos, so they decide nothing."),
    ],
)
def test_may_hold_follows_the_designs_line(n, held, gate_set, may, why):
    assert may_hold(held, n, gate_set) == (may, why)


def test_the_threshold_is_the_highest_that_keeps_false_holds_low():
    shares = ((0.6, 0.0), (0.7, 0.03), (0.8, 0.10))
    assert choose([{"low": low, "false_holds": {"share": share}} for low, share in shares]) == 0.7
    assert choose([{"low": 0.5, "false_holds": {"share": 0.2}}]) is None
    assert choose([{"low": 0.5, "false_holds": {"share": None}}]) is None  # no pair to judge it on


# --- one photo ---


def photo_with(plate_box: tuple, conf: float = 0.9, also: str | None = None) -> AnalyzeResult:
    """A car in the left half of the picture, and one plate; `also` is the number of a second
    one on the car."""
    embedding = base64.b64encode(struct.pack("<2f", 0.0, 1.0)).decode("ascii")
    car = WHITE_SEDAN.vehicle.model_copy(update={"embedding_b64": embedding})
    plate = PlateAnalysis(
        box=plate_box,
        det_conf=0.9,
        raw="51K12345",
        norm="51K12345",
        display="51K-123.45",
        line_type=None,
        conf=conf,
        valid=True,
        chars=[],
        bg_class=PlateBgClass.WHITE,
        width_px=200.0,
        sharpness=1500.0,
        mean_v=0.6,
        clipped_frac=0.0,
        tilt_deg=0.0,
    )
    second = plate.model_copy(update={"norm": also, "box": (100.0, 50.0, 300.0, 100.0)})
    return AnalyzeResult(
        image_width=1000,
        image_height=300,
        working_scale=1.0,
        vehicles=[car],
        standalone_plates=[plate, second] if also else [plate],
        models={},
        timings_ms={},
    )


ON_THE_CAR, BESIDE_IT = (100.0, 200.0, 300.0, 250.0), (700.0, 200.0, 900.0, 250.0)


def picture(kind: str) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(out, kind)
    return out.getvalue()


@pytest.mark.parametrize(
    ("found", "lane", "vehicle", "plate_read", "plate_off_vehicle"),
    [
        (photo_with(ON_THE_CAR), CAR, True, True, False),
        (photo_with(BESIDE_IT), CAR, False, True, True),
        (photo_with(BESIDE_IT, conf=0.1), CAR, False, False, False),
        (photo_with(ON_THE_CAR), MOTO, False, True, True),
        # Two numbers: the gate reads neither, so this photo says nothing about the check.
        (photo_with(ON_THE_CAR, also="51K99999"), CAR, True, False, False),
        (photo_with(BESIDE_IT, also="51K99999"), CAR, False, False, False),
        # The same number twice is one plate.
        (photo_with(ON_THE_CAR, also="51K12345"), CAR, True, True, False),
    ],
)
def test_look_keeps_what_the_gate_would_choose(
    monkeypatch, found, lane, vehicle, plate_read, plate_off_vehicle
):
    monkeypatch.setattr(measure, "analyze", lambda models, photo: found)
    got = look(None, picture("JPEG"), lane, RecognitionSettings())
    assert (got.vehicle is not None, got.plate_read, got.plate_off_vehicle) == (
        vehicle,
        plate_read,
        plate_off_vehicle,
    )
    assert got.vector == ([0.0, 1.0] if vehicle else None)


def test_the_recognizer_gets_the_photo_as_a_gate_sends_it(monkeypatch):
    """The gate's route checks each photo and encodes it again before it is analysed."""
    given = []
    monkeypatch.setattr(
        measure, "analyze", lambda models, photo: given.append(photo) or photo_with(ON_THE_CAR)
    )
    look(None, picture("PNG"), CAR, RecognitionSettings())
    [photo] = given
    assert Image.open(io.BytesIO(photo)).format == "JPEG"
    with pytest.raises(measure.UploadRejected):
        look(None, picture("GIF"), CAR, RecognitionSettings())


# --- the whole tool, with the recognizer's answers given ---

SOURCE, SAME_BY = "photos of this test", "the test says so"
LIMIT_OF_THE_LIST = "The photos of this test are made up."


class Bench:
    """Runs the tool on photos whose Looks are given. A photo whose Look is None is broken."""

    def __init__(self, root: Path):
        self.root = root
        self.reports = root / "reports"
        self.looks: dict[bytes, Look | None] = {}
        self.pairs = root / "list.csv"

    def look(self, models, photo: bytes, vehicle_class, s) -> Look:
        found = self.looks[photo]
        if found is None:
            raise ImageError("Not an image")
        return found

    def write(self, vehicles, gate_set=True, vehicle_class=CAR, models=(), keep=lambda row: True):
        """`vehicles` is {name: (Look at the entry, Look at the exit)}."""
        listed = []
        for name, looks in vehicles.items():
            touch(self.root, f"raw/{name}/1.jpg", f"raw/{name}/2.jpg")
            for side, one in zip("12", looks, strict=True):
                content = f"{name}/{side}".encode()
                (self.root / f"raw/{name}/{side}.jpg").write_bytes(content)
                self.looks[content] = one
            model = dict(models).get(name)
            listed.append(
                Vehicle(name, vehicle_class, f"raw/{name}/1.jpg", f"raw/{name}/2.jpg", model)
            )
        about = {
            "source": SOURCE,
            "licence": "none",
            "gate_set": gate_set,
            "same_by": SAME_BY,
            "limits": [LIMIT_OF_THE_LIST],
            "vehicles": {},
        }
        gate_pairs.write(self.pairs, [r for r in pairs_of(listed) if keep(r)], about)

    def run(self) -> int:
        return measure.main(
            ["--pairs", str(self.pairs), "--name", "t", "--data", str(self.root)]
        )

    def report(self) -> tuple[str, dict]:
        [markdown] = self.reports.glob("*-t.md")
        [data] = self.reports.glob("*-t.json")
        return markdown.read_text(encoding="utf-8"), json.loads(data.read_text(encoding="utf-8"))


@pytest.fixture
def bench(tmp_path, monkeypatch) -> Bench:
    made = Bench(tmp_path)
    monkeypatch.setattr(report, "REPORTS", made.reports)
    monkeypatch.setattr(measure.Models, "load", lambda folder: SimpleNamespace(versions={"m": "1"}))
    monkeypatch.setattr(measure, "look", made.look)
    return made


def same_vehicle(row: dict) -> bool:
    return row["vehicle_a"] == row["vehicle_b"]


def section(markdown: str, heading: str) -> str:
    return markdown.split(f"\n## {heading}", 1)[1].split("\n## ", 1)[0]


def counts(t: dict) -> tuple:
    return t["n"], *(t[o.value]["k"] for o in Outcome)


#: What stands above the second table of motorbikes.
MOTORBIKES_HELD = "With `motorbike_similarity_hold` on:"
FOUR = {
    "a": (WHITE_SEDAN, WHITE_SEDAN),
    "b": (WHITE_SEDAN, HALF_LIKE_IT),
    "c": (BLACK_SUV, BLACK_SUV),
    "d": (WHITE_SEDAN, NO_VEHICLE),
}


def test_the_report_counts_every_pair(bench):
    bench.write(FOUR, models={"a": "vios white", "b": "Vios white"}.items())
    assert bench.run() == 0
    markdown, data = bench.report()
    cars = data["classes"]["car"]
    # held, warned, passed, not compared. By hand: a, b, d go in white, c black; a and b leave
    # white (b half like it), c black, d is not found.
    assert counts(cars["outcomes"]["same"]) == (4, 0, 1, 2, 1)
    assert counts(cars["outcomes"]["different"]) == (12, 5, 2, 2, 3)
    assert counts(cars["outcomes"]["same_model"]) == (2, 0, 1, 1, 0)
    table = section(markdown, "What the barrier would do")
    assert "| different vehicles | 12 | 5 (41.7 %; 19.3-68.0 %) | 2 (16.7 %; " in table
    assert "| different vehicles of the same model | 2 | 0 (" in table
    assert MOTORBIKES_HELD not in table
    # 8 photos: 7 with a readable plate, all on a vehicle.
    assert (cars["plate"]["photos"], cars["plate"]["n"], cars["plate"]["k"]) == (8, 7, 0)
    assert "4 cars, 8 photos, 16 pairs" in data["test_sets"][0]


def test_the_report_names_the_settings_it_used(bench):
    bench.write(FOUR)
    assert bench.run() == 0
    markdown, data = bench.report()
    s = RecognitionSettings()
    assert f"`appearance_low` {s.appearance_low}" in section(markdown, "What the barrier would do")
    plates = section(markdown, "A plate without a vehicle")
    assert f"`plate_read` {s.plate_read}" in plates
    assert "`require_plate_on_vehicle` on" in plates and "does not apply this check" not in plates
    assert data["settings"] == s.model_dump()


def test_a_check_that_is_switched_off_is_said_to_be_off(bench, monkeypatch):
    shipped = RecognitionSettings(require_plate_on_vehicle=False)
    monkeypatch.setattr(measure, "RecognitionSettings", lambda: shipped)
    bench.write(FOUR)
    assert bench.run() == 0
    markdown, _ = bench.report()
    plates = section(markdown, "A plate without a vehicle")
    assert "`require_plate_on_vehicle` off" in plates and "does not apply this check" in plates
    assert "the plate check usually holds it" not in markdown


def test_motorbikes_are_shown_with_the_setting_off_and_on(bench):
    bench.write({"a": (MOTO_A, MOTO_A), "b": (UNLIKE_MOTO, UNLIKE_MOTO)}, vehicle_class=MOTO)
    assert bench.run() == 0
    markdown, data = bench.report()
    bikes = data["classes"]["motorbike"]
    assert counts(bikes["outcomes"]["different"]) == (2, 0, 2, 0, 0)
    assert counts(bikes["outcomes_if_motorbikes_may_be_held"]["different"]) == (2, 2, 0, 0, 0)
    assert MOTORBIKES_HELD in section(markdown, "What the barrier would do")


def test_whether_motorbikes_may_be_held_is_judged_as_if_they_were(bench):
    """With the setting off none is held, and any motorbike would pass this check."""
    bikes = {f"v{i}": (MOTO_A, UNLIKE_MOTO) for i in range(130)}
    bench.write(bikes, vehicle_class=MOTO, keep=same_vehicle)
    assert bench.run() == 0
    result = bench.report()[1]["classes"]["motorbike"]
    assert result["outcomes"]["same"]["held"]["k"] == 0
    assert result["may_hold"]["look"]["may"] is False
    assert result["may_hold"]["look"]["why"].startswith("130 of 130 held wrongly")
    row = result["appearance_low"]["rows"][0]["false_holds"]
    assert row["k"] == row["n"] > 0 and result["appearance_low"]["chosen"] is None


def named(side: int, how_many: int) -> list[str]:
    return [name for name in (f"v{i}" for i in range(400)) if half(name) == side][:how_many]


def halves() -> dict:
    """Vehicles of half 0 look 0.72 like themselves, those of half 1 only 0.62."""
    return {n: (WHITE_SEDAN, seen(0.72)) for n in named(0, 3)} | {
        n: (WHITE_SEDAN, seen(0.62)) for n in named(1, 2)
    }


def test_a_value_is_chosen_on_one_half_and_checked_on_the_other(bench):
    bench.write(halves())
    assert bench.run() == 0
    markdown, data = bench.report()
    low = data["classes"]["car"]["appearance_low"]
    assert [row["low"] for row in low["rows"]] == list(measure.LOWS)
    # 3 vehicles give 3 pairs and 6 mixed ones; the 12 pairs across the halves are in neither.
    assert {(r["false_holds"]["n"], r["catches"]["n"]) for r in low["rows"]} == {(3, 6)}
    assert [r["false_holds"]["k"] for r in low["rows"]] == [0, 0, 0, 0, 0, 3, 3, 3]
    assert low["chosen"] == 0.70
    assert (low["checked"]["false_holds"]["n"], low["checked"]["false_holds"]["k"]) == (2, 2)
    assert (low["checked"]["catches"]["n"], low["checked"]["catches"]["k"]) == (2, 2)
    text = section(markdown, "Other values of `appearance_low`")
    assert "| 0.70 (shipped) | 3 | 0 (" in text
    assert "Chosen: 0.70" in text and "That is the shipped value" in text
    # The answer for this value is under it, from the pairs that checked it.
    assert low["checked"]["may_hold"] == {
        "may": False,
        "why": "2 compared pairs of the same vehicle; 130 are needed.",
    }
    assert "May it hold with this value? No: 2 compared pairs of the same vehicle;" in text


def test_the_two_answers_name_the_value_they_are_for(bench):
    """130 vehicles that check the value 0.85, and one that chooses it."""
    names = named(0, 1) + named(1, 130)
    bench.write({name: (WHITE_SEDAN, WHITE_SEDAN) for name in names}, keep=same_vehicle)
    assert bench.run() == 0
    markdown, data = bench.report()
    result = data["classes"]["car"]
    assert result["appearance_low"]["chosen"] == 0.85
    assert result["appearance_low"]["checked"]["may_hold"]["may"] is True
    text = section(markdown, "Other values of `appearance_low`")
    assert "May it hold with this value? Yes: 0 of 130 held wrongly;" in text
    assert "That is the shipped value" not in text
    assert "`appearance_low` 0.7, the shipped value" in section(markdown, "May the check hold?")


def test_photos_that_are_not_from_a_gate_choose_and_decide_nothing(bench):
    bench.write(halves(), gate_set=False)
    assert bench.run() == 0
    markdown, data = bench.report()
    cars = data["classes"]["car"]
    assert len(cars["appearance_low"]["rows"]) == len(measure.LOWS)
    assert cars["appearance_low"]["chosen"] is None and cars["appearance_low"]["checked"] is None
    assert not cars["may_hold"]["look"]["may"] and not cars["may_hold"]["plate"]["may"]

    first = section(markdown, "Read this first")
    assert measure.NOT_GATE_PHOTOS in first
    assert "two different vehicles" in first and "20 pairs" in first  # the figure to read
    # What the same-vehicle figures are worth stands beside them.
    warning = "Do not read the figures for the same vehicle as a rate of false holds."
    assert warning in first and SAME_BY in first
    barrier = section(markdown, "What the barrier would do")
    assert warning in barrier and SAME_BY in barrier
    other_values = section(markdown, "Other values of `appearance_low`")
    assert "do not read them as a rate of false holds" in other_values
    assert "No value is chosen" in other_values and "Chosen:" not in other_values
    assert "they decide nothing" in section(markdown, "May the check hold?")
    assert "not gate photos" in markdown.splitlines()[0]


def test_a_gate_list_says_which_checks_may_hold(bench):
    bench.write({f"v{i}": (WHITE_SEDAN, WHITE_SEDAN) for i in range(130)}, keep=same_vehicle)
    assert bench.run() == 0
    markdown, data = bench.report()
    may = data["classes"]["car"]["may_hold"]
    assert may["look"] == {
        "may": True,
        "why": "0 of 130 held wrongly; the interval ends at 2.9 %.",
    }
    assert may["plate"]["may"] is True and may["plate"]["why"].startswith("0 of 130 held wrongly")
    assert measure.NOT_GATE_PHOTOS not in markdown and "Do not read" not in markdown
    assert f"How the same vehicle is known: {SAME_BY}." in section(markdown, "Read this first")


def test_pairs_that_were_not_compared_are_no_evidence_that_the_check_may_hold(bench):
    vehicles = {f"v{i}": (WHITE_SEDAN, WHITE_SEDAN) for i in range(129)}
    bench.write(vehicles | {"w": (WHITE_SEDAN, NO_VEHICLE)}, keep=same_vehicle)
    assert bench.run() == 0
    may = bench.report()[1]["classes"]["car"]["may_hold"]
    assert may["look"] == {
        "may": False,
        "why": "129 compared pairs of the same vehicle; 130 are needed.",
    }
    assert may["plate"] == {
        "may": False,
        "why": "129 pairs of the same vehicle with a readable plate in both photos;"
        " 130 are needed.",
    }


def test_the_plate_check_is_judged_by_vehicles_and_not_by_photos(bench):
    """One miss in either photo holds the driver: 2 of 130 drivers, not 2 of 260 photos."""
    vehicles = {f"v{i}": (WHITE_SEDAN, WHITE_SEDAN) for i in range(128)}
    missed = {"x": (OFF_VEHICLE, WHITE_SEDAN), "y": (WHITE_SEDAN, OFF_VEHICLE)}
    bench.write(vehicles | missed, keep=same_vehicle)
    assert bench.run() == 0
    markdown, data = bench.report()
    cars = data["classes"]["car"]
    assert (cars["plate"]["n"], cars["plate"]["k"]) == (260, 2)
    assert "| Cars | 260 | 260 | 2 (0.8 %; " in section(markdown, "A plate without a vehicle")
    assert may_hold(2, 260, True)[0] is True  # what counting photos would say
    assert cars["may_hold"]["plate"] == {
        "may": False,
        "why": "2 of 130 held wrongly; the interval ends at 5.4 %, above 3 %.",
    }


def test_a_vehicle_missed_in_both_photos_is_one_driver(bench):
    bench.write({"x": (OFF_VEHICLE, OFF_VEHICLE), "y": (WHITE_SEDAN, WHITE_SEDAN)})
    assert bench.run() == 0
    cars = bench.report()[1]["classes"]["car"]
    assert (cars["plate"]["n"], cars["plate"]["k"]) == (4, 2)
    assert (cars["plate_pairs"]["n"], cars["plate_pairs"]["k"]) == (2, 1)


def test_a_photo_that_cannot_be_opened_is_left_out_and_counted(bench, capsys):
    bench.write(FOUR | {"a": (None, WHITE_SEDAN)})
    assert bench.run() == 0
    markdown, data = bench.report()
    assert "1 photo could not be opened" in section(markdown, "Limits")
    assert (data["photos_not_opened"], data["pairs_left_out"]) == (1, 4)
    assert data["classes"]["car"]["outcomes"]["same"]["n"] == 3
    assert data["classes"]["car"]["outcomes"]["different"]["n"] == 9
    assert "raw/a/1.jpg" in capsys.readouterr().out


def test_a_photo_the_gate_would_refuse_is_left_out_too(bench, monkeypatch, capsys):
    monkeypatch.setattr(measure, "look", look)
    monkeypatch.setattr(measure, "analyze", lambda models, photo: photo_with(ON_THE_CAR))
    bench.write(FOUR)
    for path in bench.root.glob("raw/*/*.jpg"):
        path.write_bytes(picture("JPEG"))
    # Not bytes that are no picture at all: once another test has imported Ultralytics, its own
    # Image.open tries to install a package for those.
    (bench.root / "raw/a/1.jpg").write_bytes(picture("GIF"))
    assert bench.run() == 0
    markdown, data = bench.report()
    assert "1 photo could not be opened" in section(markdown, "Limits")
    assert data["photos_not_opened"] == 1
    assert "raw/a/1.jpg: Only JPEG, PNG and WebP" in capsys.readouterr().out


def test_a_list_without_a_pair_of_the_same_vehicle_is_no_error(bench):
    bench.write(FOUR, keep=lambda row: not same_vehicle(row))
    assert bench.run() == 0
    markdown, data = bench.report()
    assert data["classes"]["car"]["outcomes"]["same"]["n"] == 0
    assert data["classes"]["car"]["appearance_low"]["chosen"] is None
    row = "| the same vehicle | 0 | not enough pairs |"
    assert row in section(markdown, "What the barrier would do")
    assert "not enough pairs" in section(markdown, "Other values of `appearance_low`")


@pytest.mark.parametrize("side", [0, 1])
def test_a_half_without_vehicles_is_no_error(bench, side):
    bench.write({name: (WHITE_SEDAN, WHITE_SEDAN) for name in named(side, 2)})
    assert bench.run() == 0
    markdown, data = bench.report()
    low = data["classes"]["car"]["appearance_low"]
    if side == 0:
        assert low["chosen"] == 0.85 and low["checked"]["false_holds"]["n"] == 0
    else:
        assert low["chosen"] is None and low["rows"][0]["false_holds"]["n"] == 0
    assert "not enough pairs" in section(markdown, "Other values of `appearance_low`")


def test_a_missing_photo_stops_the_tool_before_any_work(bench, monkeypatch, capsys):
    bench.write(FOUR)
    (bench.root / "raw/c/2.jpg").unlink()
    monkeypatch.setattr(measure.Models, "load", lambda folder: pytest.fail("loaded the models"))
    assert bench.run() == 2
    assert "raw/c/2.jpg" in capsys.readouterr().err.replace("\\", "/")
    assert not bench.reports.exists()


def test_a_list_or_models_that_cannot_be_used_are_a_message(bench, monkeypatch, capsys):
    assert bench.run() == 2
    assert "list.csv" in capsys.readouterr().err

    bench.pairs.write_text("photo_a;photo_b\n", encoding="utf-8")
    assert bench.run() == 2
    assert "photo_a,photo_b,vehicle_a" in capsys.readouterr().err

    bench.write(FOUR)
    about = bench.pairs.with_suffix(".json")
    about.write_text('{"source": "x"}', encoding="utf-8")
    assert bench.run() == 2
    assert "list.json" in capsys.readouterr().err

    bench.write(FOUR)

    def no_models(folder):
        raise ModelsError("manifest.json is missing")

    monkeypatch.setattr(measure.Models, "load", no_models)
    assert bench.run() == 2
    assert "manifest.json is missing" in capsys.readouterr().err
    assert not bench.reports.exists()


def test_the_report_names_no_photo_and_no_vehicle(bench, monkeypatch):
    bench.write({"xe đỏ 59X1-234.56": (None, WHITE_SEDAN), "Hoàng": (WHITE_SEDAN, BLACK_SUV)})
    # A redirected output on Windows: the broken photo's name must not stop the tool either.
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", out)
    assert bench.run() == 0
    markdown, data = bench.report()
    text = markdown + json.dumps(data, ensure_ascii=False)
    # The folder's name alone: in JSON the backslashes of a whole path are doubled.
    for secret in ("59X1", "Hoàng", ".jpg", "raw/", bench.root.name):
        assert secret not in text


def test_the_limits_of_the_list_are_printed(bench):
    bench.write(FOUR)
    assert bench.run() == 0
    markdown, data = bench.report()
    assert f"\n- {LIMIT_OF_THE_LIST}" in section(markdown, "Limits")
    assert data["limits"] == [LIMIT_OF_THE_LIST]


def test_a_list_from_before_the_limits_still_works(bench):
    bench.write(FOUR)
    beside = bench.pairs.with_suffix(".json")
    about = json.loads(beside.read_text(encoding="utf-8"))
    del about["limits"]
    beside.write_text(json.dumps(about), encoding="utf-8")
    assert bench.run() == 0
    markdown, data = bench.report()
    assert data["limits"] == [] and LIMIT_OF_THE_LIST not in markdown
