"""A box that is not there: it posts to the bridge what the firmware would, with
synthetic photos (tools/scenes.py) and made-up echoes.

    python -m tools.fake_box --scenario park      run in the bridge's folder
    python -m tools.fake_box --save-references    three photos of the empty bay

Add --box ID when the config has more than one; tools.fake_lot plays them all.

It measures every measure_s, in the turn that the bridge gives it, and reports when the
firmware would: in the demo mode every time with a photo; in the saver mode every
report_s, with photos only for three measurements after a start, a raw change, a failed
send or a `want_photo`, and one every ten minutes. The mode, both periods and the
threshold come from the bridge's replies. Ctrl+C ends it."""

import argparse
import math
import sys
import time
from collections.abc import Callable
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import NamedTuple

import httpx
import numpy as np
import yaml

from box_bridge.config import TOKENS_FILE, VEHICLE_CLEARANCE_MM, load_config, load_tokens
from box_bridge.server import PATH
from box_bridge.sonar import sonar_vote

from . import scenes

#: The sensor's height unless told, and the roof of a parked car under it.
FLOOR_MM = 2600
CAR_MM = 1150
SAMPLES = 5
#: Photos after a start, a raw change, a failed send or a want_photo.
BURST = 3
#: Saver mode: a photo at least this often.
PHOTO_EVERY_S = 600
BACKOFF_MAX_S = 30
#: How many reports `silent` sends before it stops.
SILENT_REPORTS = 3
FW_VERSION = "fake-box-0.2"
#: Photos of a scene differ in their noise; this many are drawn, once each.
DRAWS = 8


class Scene(NamedTuple):
    #: None for the floor, at the sensor's height.
    distance_mm: int | None
    #: The photo, called with seed=.
    photo: Callable[..., np.ndarray]


def _parked_car(seed: int = 0) -> np.ndarray:
    return scenes.car(60, seed=seed)


SCENES = {
    "park": Scene(CAR_MM, _parked_car),
    "leave": Scene(None, scenes.empty),
    # The lights go off over a parked car: the sonar still sees it.
    "dark": Scene(CAR_MM, scenes.dark),
    # A parked car, then a box that says no more.
    "silent": Scene(CAR_MM, _parked_car),
}


@cache
def _jpeg(scene: str, draw: int) -> bytes:
    return scenes.jpeg(SCENES[scene].photo(seed=draw))


def next_start(start: float, period_s: float, turn: float | None, now: float) -> float:
    """When to measure next, as box_next_start_ms in the firmware: in its turn, or a period
    after the last start, and whole periods later when that has passed."""
    due = start + period_s if turn is None else turn
    if due < now:
        due += math.ceil((now - due) / period_s) * period_s
    return due


class Policy:
    """When the box reports and with what, as the firmware decides it. Times are in
    seconds on any steady clock."""

    def __init__(self, mode: str | None = None) -> None:
        #: A mode given here stays; otherwise the bridge's replies set it.
        self._pinned = mode
        self.mode = mode or "demo"
        self.measure_s = 2.0
        self.report_s = 10.0
        self.threshold_mm = FLOOR_MM - VEHICLE_CLEARANCE_MM
        self._last_raw = None
        self._burst_left = BURST
        self._fails = 0
        self._next_try = 0.0
        self._reported_at: float | None = None
        self._photo_at: float | None = None

    def step(self, now: float, raw: object) -> tuple[bool, bool]:
        """After a measurement: (send a report, with a photo)."""
        if self._last_raw is not None and raw != self._last_raw:
            self._burst_left = BURST
        self._last_raw = raw
        if now < self._next_try:
            return False, False
        photo = (
            self.mode == "demo"
            or self._burst_left > 0
            or self._photo_at is None
            or now - self._photo_at >= PHOTO_EVERY_S
        )
        # Half a period early is in time: turns move the measurements by some ms.
        due_s = self.report_s - self.measure_s / 2
        send = photo or self._reported_at is None or now - self._reported_at >= due_s
        if send:
            self._reported_at = now
        if photo:
            self._photo_at = now
            self._burst_left = max(0, self._burst_left - 1)
        return send, photo

    def sent(self, reply: dict | None, now: float) -> None:
        """The bridge's reply to a report, or None when it did not get through."""
        if reply is None:
            self._next_try = now + min(2**self._fails, BACKOFF_MAX_S)
            self._fails += 1
            self._burst_left = BURST
            return
        self._fails = 0
        self.mode = self._pinned or reply["mode"]
        self.measure_s = float(reply["measure_s"])
        self.report_s = float(reply["report_s"])
        self.threshold_mm = int(reply["threshold_mm"])
        if reply["want_photo"] and self._burst_left == 0:
            self._burst_left = BURST


class FakeBox:
    """One box over one bay. `scene` may be changed while it runs."""

    def __init__(
        self,
        client: httpx.Client,
        url: str,
        token: str,
        policy: Policy,
        scene: str,
        box_id: str = "box-1",
        out: Callable[[str], None] = print,
        floor_mm: int = FLOOR_MM,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._url = url.rstrip("/") + PATH
        self._token = token
        self._box_id = box_id
        self._out = out
        self.policy = policy
        self.scene = scene
        self.floor_mm = floor_mm
        self._clock = clock
        # From the PC's clocks, so that a second run is the same box still running
        # and its reports are not taken for repeats.
        self._seq = int(time.time())
        self.reports = 0
        self.failed = 0

    def step(self, start: float) -> float:
        """Measure once, and report if it is time to. When to do it again, on the same
        clock."""
        reply = self._measure(start)
        turn = None
        if reply is not None and "measure_in_ms" in reply:
            turn = self._clock() + reply["measure_in_ms"] / 1000
        return next_start(start, self.policy.measure_s, turn, self._clock())

    def _measure(self, now: float) -> dict | None:
        """The bridge's reply, if there was a report and it got one."""
        if self.scene == "silent" and self.reports >= SILENT_REPORTS:
            return None
        scene = SCENES[self.scene]
        distance = self.floor_mm if scene.distance_mm is None else scene.distance_mm
        samples = [distance] * SAMPLES
        send, photo = self.policy.step(now, sonar_vote(samples, self.policy.threshold_mm).vote)
        if not send:
            return None
        self._seq += 1
        self.reports += 1
        jpeg = _jpeg(self.scene, self._seq % DRAWS) if photo else None
        status, reply = self._post(samples, jpeg)
        self.failed += reply is None
        self.policy.sent(reply, now)
        self._out(
            f"{datetime.now():%H:%M:%S.%f}"[:-3]
            + f" seq={self._seq} distance={distance}"
            + f" photo={'yes' if photo else 'no'} status={status}"
        )
        if self.scene == "silent" and self.reports == SILENT_REPORTS:
            self._out("silent from now on: no more reports")
        return reply

    def _post(self, samples: list[int], jpeg: bytes | None) -> tuple[str, dict | None]:
        fields = {
            "box_id": self._box_id,
            "seq": str(self._seq),
            "mode": self.policy.mode,
            "samples_mm": str(samples),
            "rssi": "-50",
            "uptime_s": str(int(time.monotonic())),
            "fw_version": FW_VERSION,
        }
        # As files without a name, so that it is multipart with or without a photo.
        parts = [(name, (None, value)) for name, value in fields.items()]
        if jpeg is not None:
            parts.append(("photo", ("box.jpg", jpeg, "image/jpeg")))
        try:
            response = self._client.post(
                self._url, files=parts, headers={"X-Box-Token": self._token}
            )
            if response.status_code != 200:
                return str(response.status_code), None
            return "200", response.json()
        except (httpx.HTTPError, ValueError) as error:
            return type(error).__name__, None


def run(box: FakeBox, seconds: float | None) -> None:
    start = time.monotonic()
    end = math.inf if seconds is None else start + seconds
    while time.monotonic() < end:
        start = box.step(start)
        time.sleep(max(0.0, min(start, end) - time.monotonic()))


def save_references(folder: Path) -> list[Path]:
    """Three synthetic photos of the empty bay in different light. A folder that
    already has photos is left alone: they may be real ones."""
    if any(folder.glob("*.jpg")):
        raise ValueError(f"{folder} already has photos; move them away first")
    folder.mkdir(parents=True, exist_ok=True)
    images = [scenes.empty(seed=1), scenes.empty(0.7, seed=2), scenes.empty(shadow=True, seed=3)]
    paths = []
    for number, image in enumerate(images, 1):
        paths.append(folder / f"fake-empty-{number}.jpg")
        paths[-1].write_bytes(scenes.jpeg(image))
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.fake_box",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument(
        "--scenario",
        choices=SCENES,
        help="park: a car at 1150 mm. leave: the empty bay. dark: a parked car with the "
        f"lights off. silent: a parked car for {SILENT_REPORTS} reports, then nothing",
    )
    task.add_argument(
        "--save-references",
        action="store_true",
        help="write three photos of the empty bay to the box's references",
    )
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--box", metavar="ID", help="which one, if the config has more than one")
    parser.add_argument("--url", help="the bridge (default: this PC, at the config's http_port)")
    parser.add_argument(
        "--mode",
        choices=("demo", "saver"),
        help="stay in this mode; without it the bridge's replies decide, from demo",
    )
    parser.add_argument("--seconds", type=float, help="stop after this long")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        place = config.box(args.box)
        if args.save_references:
            for written in save_references(place.data_dir / "references"):
                print(f"wrote {written}")
            return 0
        token = load_tokens(args.config.parent / TOKENS_FILE, [place.box_id])[place.box_id]
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"fake_box: {error}", file=sys.stderr)
        return 2

    try:
        # trust_env off: a proxy set for the internet must not take LAN requests.
        with httpx.Client(timeout=3.0, trust_env=False) as client:
            box = FakeBox(
                client,
                args.url or f"http://127.0.0.1:{config.http_port}",
                token,
                Policy(args.mode),
                args.scenario,
                box_id=place.box_id,
                out=lambda line: print(line, flush=True),
                floor_mm=place.height_mm,
            )
            run(box, args.seconds)
    except KeyboardInterrupt:
        print("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
