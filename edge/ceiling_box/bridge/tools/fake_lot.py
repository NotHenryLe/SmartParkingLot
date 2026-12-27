"""Every box of the config at once, each as tools.fake_box plays one: it shows the bridge
and the platform with the whole lot, and counts how often neighbours measure together.

    python -m tools.fake_lot --save-references       photos of an empty bay for every box
    python -m tools.fake_lot --seconds 60            then all of them, for a minute
    python -m tools.fake_lot --stop box-m1-03 --stop-after 30
                                                     one falls silent after 30 s

Every second box of a zone stands over a vehicle. Ctrl+C ends it."""

import argparse
import math
import random
import sys
import threading
import time
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping, Sequence
from itertools import combinations
from pathlib import Path

import httpx
import yaml

from box_bridge.config import TOKENS_FILE, BoxConfig, load_config, load_tokens
from box_bridge.turns import BAYS_IN_ROW, MEASUREMENT_S

from .fake_box import FakeBox, Policy, save_references

#: The boxes start at random within this, as after a power cut.
START_WITHIN_S = 2.0
#: By then each has had a reply, and with it its turn.
SETTLED_S = 5.0
#: Bays this far apart along the rows, or nearer, hear each other.
EARSHOT_BAYS = 2


def neighbours(boxes: Iterable[BoxConfig]) -> list[tuple[str, str]]:
    """The pairs of one finger that hear each other, in the same row or across the aisle."""
    return [
        (one.box_id, other.box_id)
        for one, other in combinations(boxes, 2)
        if one.sonar_node_id == other.sonar_node_id
        and abs(one.sonar_index % BAYS_IN_ROW - other.sonar_index % BAYS_IN_ROW) <= EARSHOT_BAYS
    ]


def together(starts: Mapping[str, Sequence[float]], pairs: Iterable[tuple[str, str]]) -> int:
    """How many measurements of one box of a pair overlap one of the other's. The times
    are in order."""
    return sum(
        bisect_left(starts[other], start + MEASUREMENT_S)
        - bisect_right(starts[other], start - MEASUREMENT_S)
        for one, other in pairs
        for start in starts[one]
    )


class _Player(threading.Thread):
    """One box, until it is told to stop."""

    def __init__(self, client: httpx.Client, place: BoxConfig, token: str, url: str) -> None:
        super().__init__(daemon=True)
        self.place = place
        self.stop = threading.Event()
        #: When it measured.
        self.starts: list[float] = []
        self.box = FakeBox(
            client,
            url,
            token,
            Policy(),
            "park" if place.sonar_index % 2 == 0 else "leave",
            box_id=place.box_id,
            out=lambda line: None,
            floor_mm=place.height_mm,
        )

    def run(self) -> None:
        due = time.monotonic() + random.uniform(0, START_WITHIN_S)
        while not self.stop.wait(max(0.0, due - time.monotonic())):
            self.starts.append(time.monotonic())
            due = self.box.step(due)


def play(players: list[_Player], quiet: str | None, quiet_after: float, seconds: float) -> None:
    """All of them for so long; `quiet` stops before the others."""
    begin = time.monotonic()
    for player in players:
        player.start()
    try:
        while (passed := time.monotonic() - begin) < seconds:
            for player in players:
                named = player.place.box_id == quiet
                if named and passed >= quiet_after and not player.stop.is_set():
                    player.stop.set()
                    print(f"{quiet} stopped", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    for player in players:
        player.stop.set()
    for player in players:
        player.join(5)
    reports = sum(player.box.reports for player in players)
    failed = sum(player.box.failed for player in players)
    print(f"{reports} reports, {failed} without an answer or refused")
    settled = {
        player.place.box_id: [at for at in player.starts if at >= begin + SETTLED_S]
        for player in players
    }
    overlaps = together(settled, neighbours(player.place for player in players))
    print(
        f"neighbours measured together {overlaps} times in "
        f"{sum(map(len, settled.values()))} measurements"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.fake_lot",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--url", help="the bridge (default: this PC, at the config's http_port)")
    parser.add_argument("--seconds", type=float, default=math.inf, help="stop after this long")
    parser.add_argument("--stop", metavar="ID", help="a box that falls silent before the others")
    parser.add_argument("--stop-after", type=float, default=30.0, metavar="S", help="(default: 30)")
    parser.add_argument(
        "--save-references",
        action="store_true",
        help="write photos of an empty bay to every box's references, and end",
    )
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        if args.save_references:
            for place in config.boxes:
                save_references(place.data_dir / "references")
            print(f"wrote references for {len(config.boxes)} boxes")
            return 0
        if args.stop is not None:
            config.box(args.stop)  # it is there
        boxes = config.boxes
        tokens = load_tokens(args.config.parent / TOKENS_FILE, [box.box_id for box in boxes])
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f"fake_lot: {error}", file=sys.stderr)
        return 2
    url = args.url or f"http://127.0.0.1:{config.http_port}"
    # One client for all: making one takes 0.15 s. trust_env off: a proxy set for the
    # internet must not take LAN requests.
    with httpx.Client(
        timeout=3.0,
        trust_env=False,
        limits=httpx.Limits(max_connections=None, max_keepalive_connections=None),
    ) as client:
        players = [_Player(client, box, tokens[box.box_id], url) for box in boxes]
        print(f"{len(players)} boxes, posting to {url}", flush=True)
        play(players, args.stop, args.stop_after, args.seconds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
