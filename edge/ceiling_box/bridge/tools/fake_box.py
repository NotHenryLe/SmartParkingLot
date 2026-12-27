"""A box that is not there: it posts to the bridge what the firmware would, with
synthetic photos (tools/scenes.py) and made-up echoes.

    python -m tools.fake_box --scenario park      run in the bridge's folder
    python -m tools.fake_box --save-references    three photos of the empty bay

It measures every measure_s and reports when the firmware would: in the demo mode
every time with a photo; in the saver mode every report_s, with photos only for
three measurements after a start, a raw change, a failed send or a `want_photo`,
and one every ten minutes. The mode, both periods and the threshold come from the
bridge's replies. Ctrl+C ends it."""

import argparse
import sys
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import httpx
import numpy as np
import yaml
from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from box_bridge.config import VEHICLE_CLEARANCE_MM, load_config
from box_bridge.server import PATH
from box_bridge.sonar import sonar_vote

from . import scenes

#: The sensor's height without a config, and the roof of a parked car under it.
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
FW_VERSION = "fake-box-0.1"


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
        send = photo or self._reported_at is None or now - self._reported_at >= self.report_s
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
    ) -> None:
        self._client = client
        self._url = url.rstrip("/") + PATH
        self._token = token
        self._box_id = box_id
        self._out = out
        self.policy = policy
        self.scene = scene
        self.floor_mm = floor_mm
        # From the PC's clocks, so that a second run is the same box still running
        # and its reports are not taken for repeats.
        self._seq = int(time.time())
        self._reports = 0

    def step(self, now: float) -> None:
        """Measure once, and report if it is time to."""
        if self.scene == "silent" and self._reports >= SILENT_REPORTS:
            return
        scene = SCENES[self.scene]
        distance = self.floor_mm if scene.distance_mm is None else scene.distance_mm
        samples = [distance] * SAMPLES
        send, photo = self.policy.step(now, sonar_vote(samples, self.policy.threshold_mm).vote)
        if not send:
            return
        self._seq += 1
        self._reports += 1
        status, reply = self._post(samples, scene.photo(seed=self._seq) if photo else None)
        self.policy.sent(reply, now)
        self._out(
            f"{datetime.now():%H:%M:%S.%f}"[:-3]
            + f" seq={self._seq} distance={distance}"
            + f" photo={'yes' if photo else 'no'} status={status}"
        )
        if self.scene == "silent" and self._reports == SILENT_REPORTS:
            self._out("silent from now on: no more reports")

    def _post(self, samples: list[int], image: np.ndarray | None) -> tuple[str, dict | None]:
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
        if image is not None:
            parts.append(("photo", ("box.jpg", scenes.jpeg(image), "image/jpeg")))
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
    start = tick = time.monotonic()
    end = None if seconds is None else start + seconds
    while end is None or time.monotonic() < end:
        box.step(tick)
        tick = max(tick + box.policy.measure_s, time.monotonic())
        time.sleep(max(0.0, (tick if end is None else min(tick, end)) - time.monotonic()))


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


class _Token(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    box_token: str = Field(min_length=1, repr=False)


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
        help="write three photos of the empty bay to the config's data_dir/references",
    )
    parser.add_argument("--url", default="http://127.0.0.1:8090", help="the bridge")
    parser.add_argument(
        "--mode",
        choices=("demo", "saver"),
        help="stay in this mode; without it the bridge's replies decide, from demo",
    )
    parser.add_argument("--seconds", type=float, help="stop after this long")
    parser.add_argument(
        "--env-file",
        default=".env",
        help="where BOX_TOKEN is, unless it is in the environment (default: .env)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="the bridge's config, for the sensor's height and --save-references "
        f"(default: config.yaml; without one the floor is at {FLOOR_MM} mm)",
    )
    args = parser.parse_args(argv)

    path = args.config or Path("config.yaml")
    try:
        if args.save_references:
            for written in save_references(load_config(path).data_dir / "references"):
                print(f"wrote {written}")
            return 0
        wanted = args.config is not None or path.exists()
        floor_mm = load_config(path).height_mm if wanted else FLOOR_MM
        token = _Token(_env_file=args.env_file).box_token
    except ValidationError as error:
        fields = ", ".join(str(item["loc"][0]) for item in error.errors() if item["loc"])
        print(f"fake_box: wrong or missing: {fields or 'the file'}", file=sys.stderr)
        return 2
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"fake_box: {error}", file=sys.stderr)
        return 2

    try:
        # trust_env off: a proxy set for the internet must not take LAN requests.
        with httpx.Client(timeout=3.0, trust_env=False) as client:
            out = lambda line: print(line, flush=True)  # noqa: E731
            policy = Policy(args.mode)
            box = FakeBox(
                client, args.url, token, policy, args.scenario, out=out, floor_mm=floor_mm
            )
            run(box, args.seconds)
    except KeyboardInterrupt:
        print("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
