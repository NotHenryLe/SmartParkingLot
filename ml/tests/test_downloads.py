"""Every download the models were built from is pinned by SHA-256: the winter2897 archive, the
Barlow Condensed font and its licence, the fast-plate-ocr baseline. A file that is not the pinned
one is refused with a plain message and never used. The downloads here are file:// URLs."""

import hashlib
import zipfile
from pathlib import Path

import pytest

from spl_ml.datasets import synthetic_plates, winter2897
from spl_ml.downloads import PinMismatch, check_pinned, download_pinned, url_fetcher
from spl_ml.eval import plate
from spl_recognizer.manifest import sha256_file


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def served(tmp_path: Path, name: str, content: bytes) -> str:
    """A file:// URL serving `content`."""
    source = tmp_path / "served" / name
    source.parent.mkdir(exist_ok=True)
    source.write_bytes(content)
    return source.as_uri()


def test_a_download_that_matches_its_pin_is_kept(tmp_path):
    dest = tmp_path / "data" / "font.ttf"
    dest.parent.mkdir()
    assert download_pinned(dest, sha(b"font"), url_fetcher(served(tmp_path, "f", b"font"))) == dest
    assert dest.read_bytes() == b"font"
    assert not dest.with_name("font.ttf.part").exists()


def test_a_download_that_does_not_match_its_pin_is_refused_and_removed(tmp_path):
    dest = tmp_path / "font.ttf"
    fetch = url_fetcher(served(tmp_path, "f", b"changed upstream"))
    with pytest.raises(PinMismatch, match="not the pinned"):
        download_pinned(dest, sha(b"font"), fetch)
    assert not dest.exists() and not dest.with_name("font.ttf.part").exists()


def test_a_file_already_there_is_checked_not_downloaded_again(tmp_path):
    dest = tmp_path / "font.ttf"
    dest.write_bytes(b"font")

    def no_download(part: Path) -> None:
        raise AssertionError("downloaded again")

    assert download_pinned(dest, sha(b"font"), no_download) == dest
    dest.write_bytes(b"edited by hand")
    with pytest.raises(PinMismatch, match="font.ttf has SHA-256"):
        download_pinned(dest, sha(b"font"), no_download)
    assert dest.read_bytes() == b"edited by hand"  # refused, not deleted


def test_check_pinned_names_both_hashes(tmp_path):
    path = tmp_path / "a.bin"
    path.write_bytes(b"a")
    check_pinned(path, sha(b"a"))
    with pytest.raises(PinMismatch) as refused:
        check_pinned(path, sha(b"b"))
    assert sha(b"a") in str(refused.value) and sha(b"b") in str(refused.value)


def test_the_winter2897_archive_is_refused_unless_it_is_the_pinned_one(tmp_path):
    archive = tmp_path / winter2897.ARCHIVE
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("yolo_plate_ocr_dataset/a.txt", "0 0.5 0.5 0.1 0.1\n")
    with pytest.raises(PinMismatch, match=winter2897.ARCHIVE):
        winter2897.fetch(tmp_path)
    assert not (tmp_path / "yolo_plate_ocr_dataset").exists()  # nothing unpacked


def test_the_font_and_its_licence_come_from_a_pinned_commit(tmp_path):
    assert "/google/fonts/main/" not in synthetic_plates.FONT_URL
    commit = synthetic_plates.FONT_COMMIT
    assert len(commit) == 40 and f"/google/fonts/{commit}/" in synthetic_plates.FONT_URL
    assert set(synthetic_plates.FONT_FILES) == {"BarlowCondensed-Bold.ttf", "OFL.txt"}

    files = {"Font.ttf": b"glyphs", "OFL.txt": b"licence"}
    base = served(tmp_path, "Font.ttf", files["Font.ttf"]).rsplit("/", 1)[0] + "/"
    served(tmp_path, "OFL.txt", files["OFL.txt"])
    pins = {name: sha(content) for name, content in files.items()}
    folder = tmp_path / "fonts"
    synthetic_plates.fetch_font(folder, base, pins)
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == files
    with pytest.raises(PinMismatch, match="OFL.txt"):
        synthetic_plates.fetch_font(tmp_path / "other", base, {**pins, "OFL.txt": sha(b"x")})


@pytest.mark.models
def test_the_pins_are_the_files_the_models_were_built_from():
    fonts = synthetic_plates.FONT_PATH.parent
    baseline = plate.BASELINE_CACHE / plate.BASELINE
    pins = [
        *((fonts / name, pin) for name, pin in synthetic_plates.FONT_FILES.items()),
        (winter2897.RAW / winter2897.ARCHIVE, winter2897.ARCHIVE_SHA256),
        *((baseline / name, pin) for name, pin in plate.BASELINE_FILES.items()),
    ]
    found = {path: pin for path, pin in pins if path.is_file()}
    if not found:
        pytest.skip("none of the downloads is in ml/data")
    assert {path.name: sha256_file(path) for path in found} == {
        path.name: pin for path, pin in found.items()
    }


def test_the_baseline_files_are_refused_unless_they_are_the_pinned_ones(tmp_path, monkeypatch):
    from fast_plate_ocr.inference import hub

    folder = tmp_path / plate.BASELINE
    folder.mkdir()
    paths = [folder / name for name in plate.BASELINE_FILES]
    for path in paths:
        path.write_bytes(b"not the model")
    monkeypatch.setattr(hub, "download_model", lambda name, save_directory: tuple(paths))
    with pytest.raises(PinMismatch, match=paths[0].name):
        plate.fetch_baseline()
    monkeypatch.setattr(plate, "BASELINE_FILES", {p.name: sha(b"not the model") for p in paths})
    assert plate.fetch_baseline() == tuple(paths)
