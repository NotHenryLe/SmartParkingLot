"""Calibration from what the bridge has kept in its data_dir.

    python -m tools.calibrate references    the newest photos become the empty bay's
    python -m tools.calibrate preview       the polygon and the changed tiles on the newest photo
    python -m tools.calibrate sonar --true-mm 1500 --air-c 28
                                            the error over the last 20 reports

Add --box ID when the config has more than one: each has its own references. Run it in
the bridge's folder. The bridge reads the references and the config only when it starts:
start it again after a change."""

import argparse
import sys
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import islice
from pathlib import Path
from statistics import median
from typing import NamedTuple

import cv2
import numpy as np
import yaml

from box_bridge.camera import (
    HEIGHT,
    MIN_TEXTURE_SHARE,
    TILE,
    WIDTH,
    Bay,
    ChangeDetector,
    Inspection,
    inspect,
    load_references,
)
from box_bridge.config import BoxConfig, load_config
from box_bridge.store import newest_photos, newest_reports

#: Fewer photos than this do not show the bay in enough light.
MIN_PHOTOS = 10
SONAR_REPORTS = 20
#: The bench test's goal.
SONAR_GOAL_MM = 20
#: Distances further apart than this are not of one target that stands still.
SONAR_SPREAD_MM = 100
#: The box turns the echo's time into a distance with this speed of sound, whatever the
#: air (firmware, box_logic.c).
BOX_SOUND_M_S = 343
#: Air outside this is a slip, or degrees Fahrenheit.
AIR_C = (-20, 50)

#: OpenCV's colours are blue, green, red.
RED, GREEN, WHITE, BLACK = (0, 0, 255), (0, 255, 0), (255, 255, 255), (0, 0, 0)


class Photo(NamedTuple):
    path: Path
    jpeg: bytes
    seen: Inspection


def _newest_first(data_dir: Path) -> Iterator[tuple[Path, bytes]]:
    """The box's photos, one by one. The bridge may delete an old one meanwhile."""
    for path in newest_photos(data_dir):
        try:
            jpeg = path.read_bytes()
        except FileNotFoundError:
            continue
        yield path, jpeg


def _taken(path: Path) -> str:
    """When the bridge received the photo, in this PC's time zone."""
    at = datetime.strptime(f"{path.parent.name} {path.name[:6]}", "%Y-%m-%d %H%M%S")
    return f"{at.replace(tzinfo=UTC).astimezone():%Y-%m-%d %H:%M:%S}"


def _figures(seen: Inspection) -> str:
    return f"brightness {seen.brightness:.1f}, sharpness {seen.sharpness:.2f}"


def _smooth_floor(detector: ChangeDetector) -> str | None:
    """The bridge's own test at its start (box_bridge.__main__)."""
    if detector.texture_share >= MIN_TEXTURE_SHARE:
        return None
    return (
        f"WARNING: the floor is too smooth: texture_share is {detector.texture_share:.2f}, "
        f"{MIN_TEXTURE_SHARE:.2f} is needed. The bridge will run without the camera, with the "
        "sonar only. Paint or tape markings on the floor of the bay, then take new references."
    )


# --- references -------------------------------------------------------------------


def references(config: BoxConfig, count: int, last: int | None, replace: bool) -> None:
    """The newest `count` usable photos, or as many spread evenly over the newest `last`."""
    if last is None:
        last = count
    elif last < count:
        raise ValueError(f"--last {last} is fewer than the {count} photos to take")
    folder = config.data_dir / "references"
    occupied = folder.exists() and any(folder.iterdir())
    if occupied and not replace:
        raise ValueError(
            f"{folder} already has files. Add --replace to take new references; the old "
            "ones are then moved to a folder beside it, not deleted"
        )
    bay = Bay(config)
    chosen: list[Photo] = []
    skipped: Counter[str] = Counter()
    for path, jpeg in _newest_first(config.data_dir):
        if len(chosen) == last:
            break
        seen = inspect(jpeg, bay, config)
        if seen.fault:
            skipped[seen.fault] += 1
        else:
            chosen.append(Photo(path, jpeg, seen))
    skips = f"skipped {skipped.total()}"
    if skipped:
        skips += ": " + ", ".join(f"{number} {fault}" for fault, number in skipped.most_common())
    if len(chosen) < MIN_PHOTOS:
        raise ValueError(
            f"only {len(chosen)} usable photos in {config.data_dir} ({skips}); "
            f"at least {MIN_PHOTOS} are needed. Leave the bridge running over the empty bay"
        )
    if occupied:
        old = folder.with_name(f"references-{datetime.now():%Y-%m-%d-%H%M%S}")
        folder.rename(old)
        print(f"moved the old references to {old}")
    folder.mkdir(parents=True, exist_ok=True)
    chosen.reverse()
    if (found := len(chosen)) > count:
        # The oldest, the newest and even steps between them.
        chosen = [chosen[round(n * (found - 1) / (count - 1))] for n in range(count)]
        skips = f"of the newest {found}, {skips}"
    for photo in chosen:
        (folder / f"{photo.path.parent.name}-{photo.path.name}").write_bytes(photo.jpeg)

    print(f"copied {len(chosen)} photos to {folder} ({skips})")
    print(f"taken from {_taken(chosen[0].path)} to {_taken(chosen[-1].path)}")
    for photo in chosen:
        print(f"  {photo.path.parent.name}-{photo.path.name}  {_figures(photo.seen)}")
    lowest = min(photo.seen.sharpness for photo in chosen)
    print(f"lowest sharpness {lowest:.2f}; the config's min_sharpness is {config.min_sharpness}")
    detector = ChangeDetector([photo.seen.image for photo in chosen], config)
    print(_smooth_floor(detector) or f"texture_share {detector.texture_share:.2f}: enough")
    print(f"Now look at the photos in {folder}: the bay must be EMPTY in every one of them.")
    print("Then start the bridge again: it reads them only at its start.")


# --- preview ----------------------------------------------------------------------


def _draw(photo: np.ndarray, config: BoxConfig, bay: Bay, changed: np.ndarray) -> np.ndarray:
    """The photo with the bay's tiles, the changed ones in red, the polygon in green and
    a scale of tenths along the top and the left side, to read the corners from."""
    height, width = photo.shape
    size = np.array([width, height])
    drawn = cv2.cvtColor(photo, cv2.COLOR_GRAY2BGR)
    tile = np.array([TILE / WIDTH, TILE / HEIGHT])
    corners = [
        (tuple(np.rint((x, y) * tile * size).astype(int).tolist()),
         tuple(np.rint((x + 1, y + 1) * tile * size).astype(int).tolist()), changed[y, x])
        for y, x in np.argwhere(bay.tiles)
    ]
    red = drawn.copy()
    for start, end, differs in corners:
        if differs:
            cv2.rectangle(red, start, end, RED, cv2.FILLED)
    drawn = cv2.addWeighted(red, 0.45, drawn, 0.55, 0)
    for start, end, _ in corners:
        cv2.rectangle(drawn, start, end, (150, 150, 150), 1)
    polygon = np.rint(np.array(config.polygon) * size).astype(np.int32)
    cv2.polylines(drawn, [polygon], isClosed=True, color=GREEN, thickness=2)
    for tenth in range(1, 10):
        x, y = width * tenth // 10, height * tenth // 10
        for start, end, at in (((x, 0), (x, 8), (x - 9, 22)), ((0, y), (8, y), (11, y + 5))):
            cv2.line(drawn, start, end, WHITE, 2)
            for colour, thickness in ((BLACK, 3), (WHITE, 1)):  # readable on any photo
                cv2.putText(
                    drawn, f".{tenth}", at, cv2.FONT_HERSHEY_SIMPLEX, 0.45, colour, thickness
                )
    return drawn


def preview(config: BoxConfig) -> None:
    newest = next(_newest_first(config.data_dir), None)
    if newest is None:
        raise ValueError(f"no photo in {config.data_dir} yet")
    path, jpeg = newest
    bay = Bay(config)
    seen = inspect(jpeg, bay, config)
    if seen.image is None:
        raise ValueError(f"the newest photo cannot be read: {path}")
    print(f"photo {path}, taken {_taken(path)}")
    print(_figures(seen))
    images = load_references(config.data_dir / "references")
    changed = np.zeros_like(bay.tiles)
    if images:
        detector = ChangeDetector(images, config)
        changed = detector.changed_tiles(seen.image)
        reading = detector.observe(jpeg)
        vote = reading.vote.value if reading.vote else "none"
        ratio = "-" if reading.fill_ratio is None else f"{reading.fill_ratio:.2f}"
        print(f"fill_ratio {ratio}, vote {vote} ({reading.reason})")
        if warning := _smooth_floor(detector):
            print(warning)
    else:
        print(f"no references yet, so no vote; the photo itself is {seen.fault or 'usable'}")
    ok, data = cv2.imencode(".jpg", _draw(seen.image, config, bay, changed))
    if not ok:
        raise ValueError("the preview could not be encoded")
    target = config.data_dir / "preview.jpg"
    target.write_bytes(data.tobytes())
    print(f"wrote {target}: the polygon in green, changed tiles in red")


# --- sonar ------------------------------------------------------------------------


def _sound_m_s(air_c: float) -> float:
    return 331.3 + 0.606 * air_c


def sonar(config: BoxConfig, true_mm: int, air_c: float | None) -> None:
    """The goal is for the sensor, so it is judged without what the air's temperature
    does to the distance: at 28 C a perfect sensor reads 2561 mm for 2600."""
    rows = list(islice(newest_reports(config.data_dir), SONAR_REPORTS))
    distances = [int(row["median_mm"]) for row in rows if row["median_mm"]]
    if not distances:
        raise ValueError(
            f"no distance in the last {len(rows)} reports in {config.data_dir}"
            if rows
            else f"no reports in {config.data_dir} yet"
        )
    newest, oldest = (datetime.fromisoformat(row["ts"]).astimezone() for row in (rows[0], rows[-1]))
    print(f"last {len(rows)} reports, {oldest:%Y-%m-%d %H:%M:%S} to {newest:%Y-%m-%d %H:%M:%S}")
    if datetime.now(UTC) - newest > timedelta(minutes=1):
        print("WARNING: the newest is over a minute old: is the box still reporting?")
    if len(distances) < len(rows):
        print(f"{len(rows) - len(distances)} without an echo, left out")
    middle = median(distances)
    print(f"median {middle:g} mm, from {min(distances)} to {max(distances)} mm")
    if air_c is not None:
        middle = round(middle * _sound_m_s(air_c) / BOX_SOUND_M_S)
        print(f"corrected for air of {air_c:g} C: {middle} mm")
    error = middle - true_mm
    if max(distances) - min(distances) > SONAR_SPREAD_MM:
        print(
            "WARNING: the distances differ a lot: the target moved, or the echo is unsure. "
            f"Leave everything still for {SONAR_REPORTS} reports and run this again."
        )
    good = abs(error) <= SONAR_GOAL_MM
    verdict = "within" if good else "NOT within"
    print(f"error {error:+g} mm against {true_mm} mm: {verdict} {SONAR_GOAL_MM} mm")
    if not good and air_c is None:
        print(
            "An error that grows in proportion to the distance is the air's temperature, not "
            "the sensor: measure the air beside the box and add --air-c, in degrees Celsius."
        )


def main(argv: list[str] | None = None) -> int:
    def photos(text: str) -> int:
        if (number := int(text)) < MIN_PHOTOS:
            raise argparse.ArgumentTypeError(f"at least {MIN_PHOTOS}")
        return number

    def air(text: str) -> float:
        low, high = AIR_C
        if not low <= (degrees := float(text)) <= high:  # nan is refused as well
            raise argparse.ArgumentTypeError(f"from {low} to {high} degrees Celsius")
        return degrees

    parser = argparse.ArgumentParser(
        prog="python -m tools.calibrate",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    tasks = parser.add_subparsers(dest="task", required=True)
    task = tasks.add_parser(
        "references", help="copy the newest usable photos of the empty bay to the references"
    )
    task.add_argument("--count", type=photos, default=15, help="how many (default: 15)")
    task.add_argument(
        "--last",
        type=int,
        metavar="N",
        help="spread them evenly over the newest N usable photos (default: the newest ones)",
    )
    task.add_argument(
        "--replace", action="store_true", help="move the references that are there aside first"
    )
    tasks.add_parser("preview", help="draw on the newest photo; writes preview.jpg")
    task = tasks.add_parser("sonar", help=f"the error over the last {SONAR_REPORTS} reports")
    task.add_argument(
        "--true-mm", type=int, required=True, help="the measured distance from the sensor"
    )
    task.add_argument(
        "--air-c", type=air, metavar="DEGREES", help="judge the distance corrected for this air"
    )
    for task in tasks.choices.values():
        task.add_argument("--config", type=Path, default=Path("config.yaml"))
        task.add_argument("--box", metavar="ID", help="which one, if there are more than one")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config).box(args.box)
        # So that the paths are shown in full.
        config = config.model_copy(update={"data_dir": config.data_dir.resolve()})
        if args.task == "references":
            references(config, args.count, args.last, args.replace)
        elif args.task == "preview":
            preview(config)
        else:
            sonar(config, args.true_mm, args.air_c)
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"calibrate: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
