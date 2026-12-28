#!/usr/bin/env python3
"""Validate what the Unity simulation publishes against sp_schemas - plan 3, spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 9.2 checks 1 and 6.

    MQTT_PASSWORD=<backend's> python sim/unity/tools/verify_simbridge.py --port 41883 --seconds 1500 --stop-file STOP

Subscribes as the backend account, which may read the whole tree, and parses
every live message a simulated node publishes with the Pydantic models the
backend uses. The ingestor drops an invalid payload with a warning and carries
on, which is right in production and useless for finding out that the simulator
has published something subtly wrong for an hour; here it is a loud failure with
the payload attached. Beyond the schema it checks that every simulated topic is
one the ingestor subscribes to, that every payload but an offline will carries
sim=true, that a simulated node publishes nothing the backend has no route for
(a message on a mistyped topic would otherwise be ignored here exactly as the
ingestor ignores it), and that no two sonars that could hear each other measure
together: of the ten boxes behind one login only those that share a turn, three
bays apart, may (box_turns.py). With --sonar nodes, the ten-sensor nodes of the
runs before 2026-12-28, no two readings of a node share a timestamp and
consecutive ones are at least 60 ms apart (doc 04 section 4.5).

Retained messages are a replay of whatever ran before, and the backend's own
topics (their last segment is cmd, config, state or display) are not the
simulator's; neither counts. It stops after --seconds, or as soon as
--stop-file exists.
"""

import argparse
import asyncio
import collections
import contextlib
import os
import pathlib
import sys
from datetime import datetime, timedelta

REPO = pathlib.Path(__file__).resolve().parents[3]
for _path in (REPO / "platform" / "shared" / "sp_schemas", REPO / "platform" / "backend", pathlib.Path(__file__).parent):
    sys.path.insert(0, str(_path))

import aiomqtt  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from scripts.gen_nodes import load_nodes  # noqa: E402
from scripts.lot_geometry import ZONES  # noqa: E402
from box_turns import turns_check  # noqa: E402
from sp_schemas import topics  # noqa: E402
from sp_schemas.enums import SlotState  # noqa: E402
from sp_schemas.mqtt import (  # noqa: E402
    CardEvent,
    GateEvent,
    GateStatus,
    NodeHealth,
    SensorReadings,
    ZoneSlots,
)

#: (tree, leaf) -> model, as the ingestor routes them.
ROUTES = {
    ("gate", "event"): GateEvent,
    ("gate", "card"): CardEvent,
    ("gate", "status"): GateStatus,
    ("zone", "slots"): ZoneSlots,
    ("sensor", "readings"): SensorReadings,
    ("node", "health"): NodeHealth,
}
SIMULATED = {node.id for node in load_nodes() if node.kind != "board"}
#: A zone topic names the zone, not the node that serves it.
ZONE_NODE = {str(zone.id): zone.node_id for zone in ZONES}
#: The last segment of every topic the backend publishes to the nodes, the slot topics and the board.
BACKEND_LEAVES = {"cmd", "config", "state", "display"}
#: 60 ms between pings, less a millisecond for the timestamps' rounding.
MIN_GAP = timedelta(milliseconds=59)
#: What Unity's heartbeats say (Heartbeats.cs). The mock speaks for the same nodes under another name.
UNITY_FIRMWARE = "unity-sim-3"
#: The mock takes over 8 s after Unity's last message at the earliest, and Unity's nodes speak every 5 s.
UNITY_ENDS = timedelta(seconds=5)


def model_for(topic: str):
    parts = topic.split("/")
    return ROUTES.get((parts[2], parts[4])) if len(parts) == 5 else None


def owner_of(topic: str) -> str | None:
    """The device a topic belongs to: the node id in it, or the node serving the zone it names."""
    owner = topics.parse_node_id(topic)
    if topic.split("/")[2:3] == ["zone"]:
        return ZONE_NODE.get(owner, owner)
    return owner


def topic_is_ingested(topic: str) -> bool:
    for pattern in topics.INGEST_SUBSCRIPTIONS:
        p, t = pattern.split("/"), topic.split("/")
        if len(p) == len(t) and all(a == "+" or a == b for a, b in zip(p, t, strict=True)):
            return True
    return False


class Report:
    def __init__(self, sonar: str = "boxes") -> None:
        self.valid: collections.Counter[str] = collections.Counter()
        self.invalid: list[tuple[str, str, str]] = []
        self.not_ingested: set[str] = set()
        self.not_simulated: set[str] = set()
        self.unroutable: set[str] = set()
        self.sonar_model = sonar
        #: Of each login: when a sonar measured, and which one.
        self.sonar: dict[str, list] = collections.defaultdict(list)
        self.unity_last: datetime | None = None

    def record(self, topic: str, payload: bytes, retained: bool) -> None:
        if retained:
            return
        model = model_for(topic)
        if model is None:
            if owner_of(topic) in SIMULATED and topic.rsplit("/", 1)[-1] not in BACKEND_LEAVES:
                self.unroutable.add(topic)
            return
        try:
            parsed = model.model_validate_json(payload)
        except ValidationError as exc:
            if topics.parse_node_id(topic) != "board-1":
                self.invalid.append((topic, payload.decode("utf-8", "replace")[:400], str(exc)))
            return
        node_id = getattr(parsed, "node_id", None) or topics.parse_node_id(topic)
        if node_id not in SIMULATED:
            return
        self.valid[model.__name__] += 1
        if not topic_is_ingested(topic):
            self.not_ingested.add(topic)
        offline_will = isinstance(parsed, NodeHealth) and not parsed.online
        if parsed.sim is not True and not offline_will:
            self.not_simulated.add(topic)
        if isinstance(parsed, NodeHealth) and parsed.fw_version == UNITY_FIRMWARE:
            self.unity_last = max(parsed.ts, self.unity_last or parsed.ts)
        if isinstance(parsed, SensorReadings):
            # Unknown is the bridge's word on a box that says nothing, not a measurement.
            self.sonar[parsed.node_id] += [
                (parsed.ts, r.sensor_index) for r in parsed.readings if r.raw_state is not SlotState.UNKNOWN]

    def timestamp_violations(self) -> list[tuple[str, object, object]]:
        """Of Unity's readings only: at the end of a run the mock can be back before Unity's process is gone."""
        bad = []
        for node_id, everything in self.sonar.items():
            readings = [r for r in everything if self.unity_last is None or r[0] <= self.unity_last + UNITY_ENDS]
            if self.sonar_model == "nodes":
                ordered = sorted(ts for ts, _ in readings)
                bad += [(node_id, a, b) for a, b in zip(ordered, ordered[1:]) if b - a < MIN_GAP]
            else:
                bad += turns_check([(node_id, index, ts) for ts, index in readings])
        return bad

    def print_unroutable(self) -> None:
        if self.unroutable:
            print(f"\n  TOPICS A SIMULATED NODE PUBLISHED ON THAT THE BACKEND HAS NO ROUTE FOR "
                  f"({len(self.unroutable)}): {sorted(self.unroutable)[:5]}")

    def print(self) -> int:
        total = sum(self.valid.values())
        print("\n=== messages from the simulated nodes ===\n")
        if total == 0:
            print("  none received: is Unity running, and are the broker's address and password right?")
            self.print_unroutable()
            return 1
        for name, count in sorted(self.valid.items()):
            print(f"  {name:<16} {count:>7}")
        print(f"  {'total':<16} {total:>7}")
        ok = True
        if self.invalid:
            ok = False
            print(f"\n  INVALID PAYLOADS: {len(self.invalid)}")
            for topic, payload, error in self.invalid[:5]:
                print(f"    {topic}\n      payload: {payload}\n      {error.splitlines()[0]}")
        if self.not_ingested:
            ok = False
            print(f"\n  TOPICS THE BACKEND DOES NOT SUBSCRIBE TO: {sorted(self.not_ingested)}")
        if self.not_simulated:
            ok = False
            print(f"\n  PAYLOADS WITHOUT sim=true on: {sorted(self.not_simulated)[:5]}")
        if self.unroutable:
            ok = False
            self.print_unroutable()
        violations = self.timestamp_violations()
        readings = sum(len(stamps) for stamps in self.sonar.values())
        rule = "all distinct and at least 60 ms apart" if self.sonar_model == "nodes" else "each in its turn"
        if violations:
            ok = False
            print(f"\n  SONAR TIMESTAMPS: {len(violations)} pairs that are not {rule}")
            for node_id, a, b in violations[:5]:
                print(f"    {node_id}: {a} and {b}")
        else:
            print(f"\n  sonar timestamps: {readings} readings from {len(self.sonar)} logins, {rule}")
        print("\n  RESULT: " + ("conformant" if ok else "PROBLEMS FOUND"))
        return 0 if ok else 1


async def listen(args: argparse.Namespace, report: Report) -> None:
    async with aiomqtt.Client(
        hostname=args.host, port=args.port, username=args.username,
        password=os.environ.get("MQTT_PASSWORD") or None, identifier="spl-verify-simbridge",
    ) as client:
        await client.subscribe("spl/v1/#", qos=1)
        print(f"listening on {args.host}:{args.port} for up to {args.seconds} s", flush=True)

        async def pump() -> None:
            async for message in client.messages:
                report.record(str(message.topic), bytes(message.payload), bool(message.retain))

        task = asyncio.create_task(pump())
        loop = asyncio.get_running_loop()
        end = loop.time() + args.seconds
        try:
            while loop.time() < end and not (args.stop_file and args.stop_file.exists()):
                await asyncio.sleep(1.0)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--username", default="backend")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--stop-file", type=pathlib.Path, default=None)
    parser.add_argument("--sonar", choices=["boxes", "nodes"], default="boxes")
    args = parser.parse_args()
    report = Report(args.sonar)
    try:
        # aiomqtt registers its socket with add_reader/add_writer, which Windows' default
        # Proactor loop does not implement; the selector loop does, on every platform.
        asyncio.run(listen(args, report), loop_factory=asyncio.SelectorEventLoop)
    except aiomqtt.MqttError as exc:
        print(f"connection failed: {exc}", file=sys.stderr)
        return 2
    return report.print()


if __name__ == "__main__":
    raise SystemExit(main())
