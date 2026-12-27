"""What the bridge keeps under data_dir: the box's photos and two kinds of CSV.

labelled/ and references/ are the user's: nothing here writes or deletes them."""

import csv
import logging
import re
from collections.abc import Iterator
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from itertools import count
from os import SEEK_END
from pathlib import Path

from sp_schemas.enums import SlotState, Source

log = logging.getLogger(__name__)

#: How long photos and report files are kept.
KEEP = timedelta(days=30)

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

_REPORT_FILE = re.compile(r"reports-(\d{4}-\d{2}-\d{2})\.csv")


def _last_byte(path: Path) -> bytes:
    with path.open("rb") as file:
        file.seek(-1, SEEK_END)
        return file.read()


def append_row(path: Path, columns: tuple[str, ...], row: tuple) -> None:
    """Add a row, under a header if the file is new. None is an empty cell. The row gets
    a line of its own even where a hand edit took the last line break: joined to the
    line before, it would be lost without an error."""
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if file.tell() == 0:
            writer.writerow(columns)
        elif _last_byte(path) not in b"\r\n":
            file.write("\r\n")
        writer.writerow(row)


def newest_reports(root: Path) -> Iterator[dict[str, str]]:
    """The rows of the report files as text, the newest first. A file is read only when
    its rows are wanted."""
    for path in sorted(root.glob("reports-*.csv"), reverse=True):
        with path.open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        yield from reversed(rows)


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
    """Dates and times, in names and in rows, are UTC."""

    def __init__(self, root: Path) -> None:
        self._root = root
        root.mkdir(parents=True, exist_ok=True)

    def photo(self, jpeg: bytes, at: datetime) -> Path:
        """Keep a photo. Its name holds the time and a number and nothing the box
        or the bridge measured, so whoever labels it is not told the answer."""
        at = at.astimezone(UTC)
        folder = self._root / "photos" / f"{at:%Y-%m-%d}"
        folder.mkdir(parents=True, exist_ok=True)
        for number in count(1):
            path = folder / f"{at:%H%M%S}-{number}.jpg"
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

    def event(self, at: datetime, source: Source, state: SlotState, value: float | None) -> None:
        """A state change; value is the distance in mm or the fill ratio."""
        row = (at.astimezone(UTC).isoformat(), source.value, state.value, value)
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
        append_row(self._root / f"reports-{at:%Y-%m-%d}.csv", REPORT_COLUMNS, row)

    def purge(self, at: datetime) -> int:
        """Delete the photos and report files of the days more than KEEP ago, and
        return how many files went. A file that cannot be deleted is left."""
        oldest = (at.astimezone(UTC) - KEEP).date()
        deleted = 0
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
