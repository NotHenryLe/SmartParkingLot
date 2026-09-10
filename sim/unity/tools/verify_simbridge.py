#!/usr/bin/env python3
"""Validate everything the Unity simulation publishes against sp_schemas.

    python sim/unity/tools/verify_simbridge.py --seconds 90

Subscribes to the broker, parses every message the simulator sends with the same
Pydantic models the backend uses, and reports what conformed and what did not.

This exists because the ingestor drops an invalid payload with a warning and
carries on — which is right for production, and useless for finding out that the
simulator has been publishing something subtly wrong for an hour. Here a bad
payload is a loud failure with the offending JSON attached.

It also checks two things the schema alone cannot:

  * every topic published matches one the ingestor actually subscribes to, so a
    typo cannot hide as a message nobody receives;
  * no two ultrasonic readings from adjacent sensors share a timestamp, which is
    the Phase 4 DoD's cross-talk check.
"""

import argparse
import asyncio
import collections
import json
import os
import sys
from datetime import datetime

try:
    import aiomqtt
except ImportError:  # pragma: no cover - guidance is more useful than a stack trace
    sys.exit("aiomqtt is required:  pip install aiomqtt")

from pydantic import ValidationError
from sp_schemas import topics
from sp_schemas.mqtt import (
    CardEvent,
    GateEvent,
    GateStatus,
    NodeHealth,
    SensorReadings,
    ZoneSlots,
)

#: topic leaf -> model. Mirrors the ingestor's routing table.
ROUTES = {
    ("gate", "event"): GateEvent,
    ("gate", "card"): CardEvent,
    ("gate", "status"): GateStatus,
    ("zone", "slots"): ZoneSlots,
    ("sensor", "readings"): SensorReadings,
    ("node", "health"): NodeHealth,
}


def model_for(topic: str):
    parts = topic.split("/")
    if len(parts) < 5:
        return None
    return ROUTES.get((parts[2], parts[4]))


def topic_is_ingested(topic: str) -> bool:
    """Would the backend's own subscriptions deliver this message?"""
    for pattern in topics.INGEST_SUBSCRIPTIONS:
        p, t = pattern.split("/"), topic.split("/")
        if len(p) != len(t):
            continue
        if all(a == "+" or a == b for a, b in zip(p, t)):
            return True
    return False


class Report:
    def __init__(self) -> None:
        self.valid = collections.Counter()
        self.invalid: list[tuple[str, str, str]] = []
        self.unroutable: set[str] = set()
        self.not_ingested: set[str] = set()
        self.not_simulated: list[str] = []
        #: (sensor_index, timestamp) pairs, for the cross-talk check.
        self.sonar_pings: list[tuple[int, datetime]] = []

    def record(self, topic: str, payload: bytes) -> None:
        if not topic_is_ingested(topic):
            self.not_ingested.add(topic)

        model = model_for(topic)
        if model is None:
            self.unroutable.add(topic)
            return

        try:
            parsed = model.model_validate_json(payload)
        except ValidationError as exc:
            self.invalid.append((topic, payload.decode("utf-8", "replace")[:400], str(exc)))
            return

        self.valid[model.__name__] += 1

        # Doc 05 §4: every simulated payload carries sim=true so the evaluation
        # queries can exclude it. A simulator that forgot this would quietly
        # contaminate the comparison study.
        if getattr(parsed, "sim", None) is False:
            self.not_simulated.append(topic)

        if isinstance(parsed, SensorReadings):
            for reading in parsed.readings:
                self.sonar_pings.append((reading.sensor_index, parsed.ts))

    def crosstalk_violations(self) -> list[tuple[int, int, datetime]]:
        """Adjacent sensors that fired at the same instant.

        Doc 04 §4.5 requires strictly round-robin firing so a stale echo from
        sensor k cannot be received by sensor k+1. Identical timestamps on
        neighbouring sensors mean the node batched them, and the requirement
        cannot be checked from the stored data at all.
        """
        by_time: dict[datetime, list[int]] = collections.defaultdict(list)
        for index, ts in self.sonar_pings:
            by_time[ts].append(index)

        violations = []
        for ts, indices in by_time.items():
            ordered = sorted(indices)
            for a, b in zip(ordered, ordered[1:]):
                if b - a == 1:
                    violations.append((a, b, ts))
        return violations

    def print(self, seconds: int) -> int:
        print(f"\n=== {seconds} s of traffic from the simulator ===\n")

        total = sum(self.valid.values())
        if total == 0:
            print("  no messages received.")
            print("  Is Unity in Play mode, and are the broker credentials right?")
            return 1

        print("  validated against sp_schemas:")
        for name, count in sorted(self.valid.items()):
            print(f"    {name:<16} {count:>5}")
        print(f"    {'total':<16} {total:>5}")

        ok = True

        if self.invalid:
            ok = False
            print(f"\n  INVALID PAYLOADS: {len(self.invalid)}")
            for topic, payload, error in self.invalid[:5]:
                print(f"    {topic}\n      payload: {payload}\n      {error.splitlines()[0]}")
        else:
            print("\n  invalid payloads: none")

        if self.unroutable:
            print(f"\n  topics with no model (not necessarily wrong): {sorted(self.unroutable)}")

        if self.not_ingested:
            ok = False
            print("\n  TOPICS THE BACKEND DOES NOT SUBSCRIBE TO — these messages go nowhere:")
            for topic in sorted(self.not_ingested):
                print(f"    {topic}")

        if self.not_simulated:
            ok = False
            print(f"\n  PAYLOADS WITHOUT sim=true: {len(self.not_simulated)}")
            print("    These would enter the comparison study (doc 05 §4).")
            for topic in sorted(set(self.not_simulated))[:5]:
                print(f"    {topic}")

        violations = self.crosstalk_violations()
        if violations:
            ok = False
            print(f"\n  CROSS-TALK: {len(violations)} adjacent sensor pairs share a timestamp")
            for a, b, ts in violations[:5]:
                print(f"    sensors {a} and {b} both at {ts.isoformat()}")
        elif self.sonar_pings:
            print(f"\n  cross-talk: none across {len(self.sonar_pings)} ultrasonic readings"
                  f" (doc 04 §4.5, Phase 4 DoD)")

        print()
        print("  RESULT: " + ("conformant" if ok else "PROBLEMS FOUND — see above"))
        return 0 if ok else 1


async def listen(args, report: Report) -> None:
    async with aiomqtt.Client(
        hostname=args.host,
        port=args.port,
        username=args.username or None,
        password=args.password or None,
        identifier="spl-verify-simbridge",
    ) as client:
        await client.subscribe("spl/v1/#", qos=1)
        print(f"listening on {args.host}:{args.port} for {args.seconds} s…")

        async def pump():
            async for message in client.messages:
                report.record(str(message.topic), bytes(message.payload))

        try:
            await asyncio.wait_for(pump(), timeout=args.seconds)
        except asyncio.TimeoutError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("MQTT_HOST", "localhost"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
    parser.add_argument("--username", default=os.environ.get("MQTT_USERNAME", "backend"))
    parser.add_argument("--password", default=os.environ.get("MQTT_PASSWORD", ""))
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()

    if not args.password:
        print("warning: no password given; the broker will refuse the connection "
              "(allow_anonymous is false).", file=sys.stderr)

    report = Report()
    try:
        asyncio.run(listen(args, report))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"connection failed: {exc}", file=sys.stderr)
        return 2

    return report.print(args.seconds)


if __name__ == "__main__":
    raise SystemExit(main())
