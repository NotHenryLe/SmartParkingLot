import csv
import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image
from sp_schemas.enums import VehicleClass

from spl_ml.datasets import gate_pairs
from spl_ml.datasets.gate_pairs import (
    COLUMNS,
    Vehicle,
    main,
    own_vehicles,
    pairs_of,
    vtid2_vehicles,
)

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
    assert set(about) == {"source", "licence", "gate_set", "same_by", "vehicles"}
    assert about["gate_set"] is True and about["vehicles"] == {"motorbike": 2}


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


def test_vtid2_that_is_not_on_the_disk_is_not_downloaded(tmp_path, capsys):
    assert main(["vtid2", "--data", str(tmp_path)]) == 2
    assert "step 5 of ml/README.md" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
