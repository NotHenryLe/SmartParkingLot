"""What the bridge keeps on disk."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sp_schemas.enums import SlotState, Source

from box_bridge.store import Store, append_row

NOW = datetime(2026, 12, 22, 8, 30, 5, tzinfo=UTC)


def files(root):
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def report(store, at, **values):
    empty = dict.fromkeys(
        ("median_mm", "battery_mv", "rssi", "fill_ratio", "camera_reason"), None
    )
    store.report(at, **(empty | {"seq": 1, "mode": "demo", "valid_samples": 0, "uptime_s": 9}
                        | values))


def test_a_photo_is_named_by_its_time_and_a_number_and_nothing_else(tmp_path):
    store = Store(tmp_path)
    first, second = store.photo(b"one", NOW), store.photo(b"two", NOW)
    assert first == tmp_path / "photos" / "2026-12-22" / "083005-1.jpg"
    assert second.name == "083005-2.jpg"
    assert (first.read_bytes(), second.read_bytes()) == (b"one", b"two")


def test_a_restarted_bridge_overwrites_no_photo(tmp_path):
    first = Store(tmp_path).photo(b"one", NOW)
    assert Store(tmp_path).photo(b"two", NOW) != first and first.read_bytes() == b"one"


class FullDisk:
    """A file that takes half of what is written and then has no room."""

    def __init__(self, file):
        self.file = file

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.file.close()

    def write(self, data):
        self.file.write(data[: len(data) // 2])
        raise OSError(28, "No space left on device")


@pytest.mark.parametrize("unlink_fails", [False, True], ids=["removed", "cannot be removed"])
def test_a_photo_that_cannot_be_written_leaves_no_half_file(tmp_path, monkeypatch, unlink_fails):
    store = Store(tmp_path)
    real_open = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *args: FullDisk(real_open(self, *args)))
    if unlink_fails:

        def locked(self, missing_ok=False):
            raise PermissionError(13, "in use")

        monkeypatch.setattr(Path, "unlink", locked)
    with pytest.raises(OSError, match="No space left"):
        store.photo(b"jpeg", NOW)
    assert len(files(tmp_path)) == (1 if unlink_fails else 0)


def test_events_have_one_header_after_two_openings(tmp_path):
    Store(tmp_path).event(NOW, Source.ULTRASONIC, SlotState.OCCUPIED, 1150)
    Store(tmp_path).event(NOW, Source.CAMERA, SlotState.UNKNOWN, None)
    assert (tmp_path / "events.csv").read_text(encoding="utf-8").splitlines() == [
        "ts,source,state,value",
        "2026-12-22T08:30:05+00:00,ultrasonic,occupied,1150",
        "2026-12-22T08:30:05+00:00,camera,unknown,",
    ]


def test_reports_go_into_the_file_of_their_utc_day(tmp_path):
    store = Store(tmp_path)
    report(store, NOW)
    report(store, NOW, seq=2, median_mm=2600, valid_samples=5)
    report(store, NOW + timedelta(days=1))
    assert (tmp_path / "reports-2026-12-22.csv").read_text(encoding="utf-8").splitlines() == [
        "ts,seq,mode,median_mm,valid_samples,battery_mv,rssi,uptime_s,fill_ratio,camera_reason",
        "2026-12-22T08:30:05+00:00,1,demo,,0,,,9,,",
        "2026-12-22T08:30:05+00:00,2,demo,2600,5,,,9,,",
    ]
    assert (tmp_path / "reports-2026-12-23.csv").is_file()


@pytest.mark.parametrize("line_break", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("last", [True, False], ids=["whole", "last line break missing"])
def test_a_row_gets_its_own_line_after_a_hand_edit(tmp_path, line_break, last):
    """An editor may leave the file without its last line break."""
    path = tmp_path / "trials.csv"
    kept = f"at,note{line_break}1,Vị trí{line_break if last else ''}".encode()
    path.write_bytes(kept)
    append_row(path, ("at", "note"), ("2", "Vios"))
    append_row(path, ("at", "note"), ("3", "Vios"))
    written = path.read_bytes()
    assert written.startswith(kept)  # nothing of the person's is touched
    assert written.decode().splitlines() == ["at,note", "1,Vị trí", "2,Vios", "3,Vios"]


def test_an_emptied_file_gets_its_header_again(tmp_path):
    path = tmp_path / "trials.csv"
    path.touch()
    append_row(path, ("at", "note"), ("1", "Vios"))
    assert path.read_text(encoding="utf-8").splitlines() == ["at,note", "1,Vios"]


def test_purge_drops_old_photos_and_reports_and_nothing_else(tmp_path):
    store = Store(tmp_path)
    for days in (31, 30, 0):
        store.photo(b"jpeg", NOW - timedelta(days=days))
        report(store, NOW - timedelta(days=days))
    store.event(NOW - timedelta(days=90), Source.CAMERA, SlotState.FREE, 0.0)
    kept = ("labelled/2026-01-01/083005-1.jpg", "references/a.jpg", "photos/notes/a.jpg")
    for name in kept:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"jpeg")
    assert store.purge(NOW) == 2
    assert files(tmp_path) == sorted(
        (
            "events.csv",
            *kept,
            "photos/2026-11-22/083005-1.jpg",
            "photos/2026-12-22/083005-1.jpg",
            "reports-2026-11-22.csv",
            "reports-2026-12-22.csv",
        )
    )
    assert not (tmp_path / "photos" / "2026-11-21").exists()


def test_purging_an_empty_store_does_nothing(tmp_path):
    assert Store(tmp_path / "data").purge(NOW) == 0
