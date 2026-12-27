"""What the bridge keeps on disk."""

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sp_schemas.enums import SlotState, Source

from box_bridge.store import Store, append_row, newest_photos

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
    first, second = store.photo(b"one", NOW, keep=True), store.photo(b"two", NOW, keep=True)
    assert first == tmp_path / "photos" / "2026-12-22" / "083005-1.jpg"
    assert second.name == "083005-2.jpg"
    assert (first.read_bytes(), second.read_bytes()) == (b"one", b"two")


# --- which photos stay ----------------------------------------------------------------


def after(**time):
    return NOW + timedelta(**time)


def test_one_photo_in_ten_minutes_stays_and_the_others_are_recent(tmp_path):
    store = Store(tmp_path)
    kept = [
        minute
        for minute in range(0, 31, 2)
        if store.photo(b"jpeg", after(minutes=minute)).parts[-3] == "photos"
    ]
    assert kept == [0, 10, 20, 30]


def test_a_photo_worth_another_look_stays_and_restarts_the_ten_minutes(tmp_path):
    store = Store(tmp_path)
    kept = [
        minute
        for minute in range(0, 21, 2)
        if store.photo(b"jpeg", after(minutes=minute), keep=minute == 6).parts[-3] == "photos"
    ]
    assert kept == [0, 6, 16]


def test_a_box_that_keeps_all_its_photos_has_none_that_are_only_recent(tmp_path):
    store = Store(tmp_path, keep_all=True)
    for second in range(0, 1200, 60):
        store.photo(b"jpeg", after(seconds=second))
    assert len(list(tmp_path.glob("photos/*/*.jpg"))) == 20
    assert not (tmp_path / "recent").exists()


def recent(root):
    return [path.name for path in sorted(root.glob("recent/*/*.jpg"))]


def test_a_recent_photo_goes_after_ten_minutes(tmp_path):
    store = Store(tmp_path)
    for second in range(0, 1202, 2):  # as a box does in the demo mode, for 20 minutes
        store.photo(b"jpeg", after(seconds=second))
    left = recent(tmp_path)
    assert 299 <= len(left) <= 330  # ten minutes, and at most one more until they are thinned
    assert left[-1] == "085003-1.jpg"  # the one 2 s later is kept
    assert len(list(tmp_path.glob("photos/*/*.jpg"))) == 3


def test_recent_photos_of_before_a_restart_go_too(tmp_path):
    """Or every restart would leave ten minutes of them behind for good."""
    before = Store(tmp_path)
    for second in range(0, 60, 2):
        before.photo(b"jpeg", after(seconds=second))
    assert len(recent(tmp_path)) == 29
    Store(tmp_path).photo(b"jpeg", after(minutes=12))
    assert recent(tmp_path) == []


def test_midnight_leaves_no_empty_folder_of_recent_photos(tmp_path):
    store = Store(tmp_path)
    night = datetime(2026, 12, 22, 23, 59, 50, tzinfo=UTC)
    for second in range(0, 1200, 10):
        store.photo(b"jpeg", night + timedelta(seconds=second))
    assert [folder.name for folder in (tmp_path / "recent").iterdir()] == ["2026-12-23"]


def test_photos_of_one_second_have_different_names_wherever_they_are(tmp_path):
    """calibrate copies them into one folder."""
    store = Store(tmp_path)
    paths = [store.photo(b"jpeg", NOW, keep=n == 2) for n in range(4)]
    assert [path.parts[-3] for path in paths] == ["photos", "recent", "photos", "recent"]
    assert [path.name for path in paths] == [f"083005-{n}.jpg" for n in (1, 2, 3, 4)]


def test_the_newest_photos_come_first_wherever_they_are(tmp_path):
    store = Store(tmp_path)
    paths = [store.photo(b"jpeg", after(minutes=minute)) for minute in range(0, 14, 4)]
    paths += [store.photo(b"jpeg", after(minutes=12)) for _ in range(10)]  # up to ...-11.jpg
    (tmp_path / "photos" / "2026-12-22" / "notes.jpg").write_bytes(b"not the bridge's")
    there = [path for path in paths if path.exists()]
    assert newest_photos(tmp_path) == there[::-1] and len(there) >= 13


def test_a_recent_photo_that_is_in_use_does_not_stop_the_next(tmp_path, monkeypatch, caplog):
    store = Store(tmp_path)
    store.photo(b"jpeg", NOW)
    store.photo(b"jpeg", after(seconds=2))

    def locked(self, missing_ok=False):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(Path, "unlink", locked)
    assert store.photo(b"jpeg", after(minutes=11)).exists()
    assert "could not delete" in caplog.text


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


def test_the_days_report_file_is_opened_once(tmp_path, monkeypatch):
    """Windows' virus scanner reads the file at every close: 20 ms a row and rising, and
    sixty boxes send 30 rows a second."""
    store, opened, original = Store(tmp_path), [], Path.open

    def counting(self, *args, **kwargs):
        opened.append(self.name)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counting)
    for second in range(50):
        report(store, after(seconds=second), seq=second)
        # Each row is there for the tools at once.
        assert (tmp_path / "reports-2026-12-22.csv").read_bytes().count(b"\n") == second + 2
    assert opened.count("reports-2026-12-22.csv") <= 50 + 2  # read_bytes opens it too


def test_a_row_that_could_not_be_written_does_not_spoil_the_next(tmp_path, monkeypatch):
    store = Store(tmp_path)
    report(store, NOW, seq=1)
    file = store._reports

    class Full:
        def __getattr__(self, name):
            return getattr(file, name)

        def flush(self):
            raise OSError(28, "No space left on device")

    store._reports = Full()
    with pytest.raises(OSError):
        report(store, NOW, seq=2)
    report(store, NOW, seq=3)
    with (tmp_path / "reports-2026-12-22.csv").open(newline="", encoding="utf-8") as rows:
        numbers = [row["seq"] for row in csv.DictReader(rows)]
    assert numbers[0] == "1" and numbers[-1] == "3"


def test_the_report_file_of_a_box_silent_for_a_month_can_be_deleted(tmp_path):
    store = Store(tmp_path)
    report(store, NOW)
    assert store.purge(after(days=31)) == 1
    report(store, after(days=31))
    assert files(tmp_path) == ["reports-2027-01-22.csv"]


def test_purge_drops_old_photos_and_reports_and_nothing_else(tmp_path):
    store = Store(tmp_path)
    for days in (31, 30, 0):
        store.photo(b"jpeg", NOW - timedelta(days=days), keep=True)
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


def test_purge_drops_what_a_box_that_fell_silent_left_in_recent(tmp_path):
    store = Store(tmp_path)
    for second in (0, 2, 4):
        store.photo(b"jpeg", after(seconds=second))
    assert store.purge(after(hours=1)) == 2
    assert files(tmp_path) == ["photos/2026-12-22/083005-1.jpg"]


def test_purging_an_empty_store_does_nothing(tmp_path):
    assert Store(tmp_path / "data").purge(NOW) == 0
