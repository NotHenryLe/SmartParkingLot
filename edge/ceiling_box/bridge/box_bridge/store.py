"""What the bridge keeps of one box, in the box's own folder: photos and two kinds of CSV.

Sixty boxes take some 39 GB of photos a day. So every photo stays for ten minutes, in
recent/, and only those worth another look for 30 days, in photos/.

labelled/ and references/ are the user's: nothing here writes or deletes them."""

import csv
import logging
import re
import threading
from collections.abc import Iterator
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from itertools import count
from os import SEEK_END
from pathlib import Path
from typing import TextIO

from sp_schemas.enums import SlotState, Source

log = logging.getLogger(__name__)

#: How long photos/ and the report files are kept.
KEEP = timedelta(days=30)
#: How long recent/ is, and the longest that photos/ goes without a new one.
RECENT = timedelta(minutes=10)
#: recent/ is thinned this often, so it can be this much longer.
THIN_EVERY = timedelta(minutes=1)

EVENT_COLUMNS = ("ts", "source", "state", "value")
REPORT_COLUMNS = (
    "ts",
    "seq",
    "mode",
    "median_mm",
    "valid_samples",
    "battery_mv",
    "rssi",
    "uptime_s",
    "fill_ratio",
    "camera_reason",
)

_PHOTO_FILE = re.compile(r"(\d{6})-(\d+)\.jpg")
_REPORT_FILE = re.compile(r"reports-(\d{4}-\d{2}-\d{2})\.csv")


def _last_byte(path: Path) -> bytes:
    with path.open("rb") as file:
        file.seek(-1, SEEK_END)
        return file.read()


def _open_for_rows(path: Path, columns: tuple[str, ...]) -> TextIO:
    """A CSV file to add rows to, with a header if it is new. The first row gets a line
    of its own even where a hand edit took the last line break: joined to the line
    before, it would be lost without an error."""
    file = path.open("a", newline="", encoding="utf-8")
    try:
        if file.tell() == 0:
            csv.writer(file).writerow(columns)
        elif _last_byte(path) not in b"\r\n":
            file.write("\r\n")
    except OSError:
        file.close()
        raise
    return file


def append_row(path: Path, columns: tuple[str, ...], row: tuple) -> None:
    """Add a row. None is an empty cell."""
    with _open_for_rows(path, columns) as file:
        csv.writer(file).writerow(row)


def newest_reports(root: Path) -> Iterator[dict[str, str]]:
    """The rows of the report files as text, the newest first. A file is read only when
    its rows are wanted."""
    for path in sorted(root.glob("reports-*.csv"), reverse=True):
        with path.open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        yield from reversed(rows)


def _taken(path: Path) -> tuple[datetime, int] | None:
    """When a photo came and its number in that second, from <day>/<time>-<number>.jpg;
    None for a file the bridge did not write."""
    match = _PHOTO_FILE.fullmatch(path.name)
    try:
        at = datetime.strptime(f"{path.parent.name} {match[1]}", "%Y-%m-%d %H%M%S")
    except (TypeError, ValueError):
        return None
    return at.replace(tzinfo=UTC), int(match[2])


def newest_photos(root: Path) -> list[Path]:
    """All the photos there are, the newest first."""
    found = []
    for folder in ("photos", "recent"):
        for path in root.glob(f"{folder}/*/*.jpg"):
            if taken := _taken(path):
                found.append((taken, path))
    return [path for _, path in sorted(found, reverse=True)]


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _delete(path: Path) -> bool:
    try:
        path.unlink()
    except OSError as error:
        log.warning("could not delete %s: %s", path, error)
        return False
    return True


class Store:
    """Dates and times, in names and in rows, are UTC. The box's reports and the bridge's
    timer both write here, from two threads."""

    def __init__(self, root: Path, keep_all: bool = False) -> None:
        """`keep_all` puts every photo into photos/."""
        self._root = root
        self._keep_all = keep_all
        self._lock = threading.Lock()
        self._kept_at: datetime | None = None
        self._thinned_at: datetime | None = None
        #: The day's report file. It stays open: Windows' virus scanner reads a file at
        #: every close, some 20 ms a row, and sixty boxes send 30 rows a second.
        self._reports: TextIO | None = None
        self._reports_path: Path | None = None
        root.mkdir(parents=True, exist_ok=True)

    def photo(self, jpeg: bytes, at: datetime, keep: bool = False) -> Path:
        """Store a photo; `keep` says that it is worth another look. Its name holds the
        time and a number and nothing the box or the bridge measured, so whoever labels it
        is not told the answer."""
        at = at.astimezone(UTC)
        with self._lock:
            keep = keep or self._keep_all or self._kept_at is None or at - self._kept_at >= RECENT
            path = self._write(jpeg, at, "photos" if keep else "recent")
            if keep:
                self._kept_at = at
            if self._thinned_at is None or at - self._thinned_at >= THIN_EVERY:
                self._thinned_at = at
                self._thin(at)
        return path

    def _write(self, jpeg: bytes, at: datetime, name: str) -> Path:
        folder = self._root / name / f"{at:%Y-%m-%d}"
        folder.mkdir(parents=True, exist_ok=True)
        other = self._root / ("recent" if name == "photos" else "photos") / folder.name
        for number in count(1):
            file_name = f"{at:%H%M%S}-{number}.jpg"
            if (other / file_name).exists():
                continue
            path = folder / file_name
            try:
                file = path.open("xb")
            except FileExistsError:
                continue
            try:
                with file:
                    file.write(jpeg)
            except OSError:
                with suppress(OSError):  # the write's error is the one to report
                    path.unlink()
                raise
            return path

    def _thin(self, at: datetime) -> int:
        """Delete what is in recent/ for longer than that: also what an earlier run of the
        bridge left there."""
        deleted = 0
        for folder in self._root.glob("recent/*"):
            for path in folder.glob("*.jpg"):
                taken = _taken(path)
                if taken and at - taken[0] > RECENT:
                    deleted += _delete(path)
            with suppress(OSError):  # not empty, or in use
                folder.rmdir()
        return deleted

    def event(self, at: datetime, source: Source, state: SlotState, value: float | None) -> None:
        """A state change; value is the distance in mm or the fill ratio."""
        row = (at.astimezone(UTC).isoformat(), source.value, state.value, value)
        with self._lock:
            append_row(self._root / "events.csv", EVENT_COLUMNS, row)

    def report(
        self,
        at: datetime,
        *,
        seq: int,
        mode: str,
        median_mm: int | None,
        valid_samples: int,
        battery_mv: int | None,
        rssi: int | None,
        uptime_s: int,
        fill_ratio: float | None,
        camera_reason: str | None,
    ) -> None:
        """One accepted report, for calibration and the battery measurement."""
        at = at.astimezone(UTC)
        row = (
            at.isoformat(),
            seq,
            mode,
            median_mm,
            valid_samples,
            battery_mv,
            rssi,
            uptime_s,
            fill_ratio,
            camera_reason,
        )
        path = self._root / f"reports-{at:%Y-%m-%d}.csv"
        with self._lock:
            if self._reports is None or self._reports_path != path:
                self._close_reports()
                self._reports, self._reports_path = _open_for_rows(path, REPORT_COLUMNS), path
            try:
                csv.writer(self._reports).writerow(row)
                self._reports.flush()  # the tools read it meanwhile
            except OSError:
                self._close_reports()
                raise

    def _close_reports(self) -> None:
        file, self._reports = self._reports, None
        if file is not None:
            with suppress(OSError):  # what it still holds could not be written
                file.close()

    def purge(self, at: datetime) -> int:
        """Delete the photos and report files of the days more than KEEP ago, and what is
        old in recent/, and return how many files went. A file that cannot be deleted is
        left."""
        at = at.astimezone(UTC)
        oldest = (at - KEEP).date()
        with self._lock:  # a photo is written into a folder that is there
            deleted = self._thin(at)
            self._close_reports()  # it may be a box that fell silent a month ago
        for folder in self._root.glob("photos/*"):
            day = _day(folder.name)
            if day is None or day >= oldest:
                continue
            deleted += sum(_delete(path) for path in folder.glob("*.jpg"))
            with suppress(OSError):  # not empty, or in use
                folder.rmdir()
        for path in self._root.glob("reports-*.csv"):
            match = _REPORT_FILE.fullmatch(path.name)
            day = _day(match[1]) if match else None
            if day is not None and day < oldest:
                deleted += _delete(path)
        return deleted
