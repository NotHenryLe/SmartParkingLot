#!/usr/bin/env python3
"""E13 - how long the plan keeps showing the bays of a node that has fallen silent.

    python Report/measurements/e13_silent.py        # after stack.py up

Ten stand-ins, one for each node of the lot, send a heartbeat every 5 s and state their bays once. Then
each of them stops sending at its own moment, spread over one heartbeat, while the MQTT connection stays
open: the broker cannot tell that anything is wrong. The clock runs from the last heartbeat until every
bay of the node reads UNKNOWN for that source. Two rounds take about 80 seconds.
"""

import json
import sys
import time
from datetime import UTC, datetime
from uuid import uuid4

import common
import paho.mqtt.client as paho
import stack

sys.path.insert(0, str(common.REPO / "platform" / "backend"))
from scripts.lot_geometry import ZONES, slots_for

HEARTBEAT_S, ROUNDS, GIVE_UP_S = 5.0, 2, 45.0


def nodes() -> dict[str, tuple[str, dict[int, list[str]]]]:
    """node id -> (source, zone -> bay codes)."""
    found: dict[str, tuple[str, dict[int, list[str]]]] = {}
    for zone in ZONES:
        for bay in slots_for(zone):
            for node, source in ((zone.node_id, "camera"), (bay.sonar_node_id, "ultrasonic")):
                found.setdefault(node, (source, {}))[1].setdefault(zone.id, []).append(bay.code)
    return found


def beat(mqtt: paho.Client, node: str) -> None:
    mqtt.publish(f"spl/v1/node/{node}/health", json.dumps({
        "node_id": node, "ts": datetime.now(UTC).isoformat(), "online": True, "fw_version": "report"}), qos=1)


def state_bays(mqtt: paho.Client, node: str, source: str, zones: dict[int, list[str]]) -> None:
    extra = {"fill_ratio": 0.1} if source == "camera" else {}
    for zone, bays in zones.items():
        mqtt.publish(f"spl/v1/zone/{zone}/slots", json.dumps({
            "event_id": str(uuid4()), "node_id": node, "ts": datetime.now(UTC).isoformat(), "source": source,
            "slots": [{"slot_id": bay, "state": "free", "confidence": 0.9, **extra} for bay in bays]}), qos=1)


def states() -> dict[tuple[str, str], str]:
    return {(code, source): state for code, camera, sonar in stack.psql(
        "select s.code, coalesce(t.camera_state::text, 'unknown'), coalesce(t.ultrasonic_state::text, 'unknown') "
        "from slots s join slot_state t on t.slot_id = s.id")
        for source, state in (("camera", camera), ("ultrasonic", sonar))}


def one_round(mqtt: paho.Client, lot: dict) -> list[dict]:
    began = time.perf_counter()
    last, stop_at, seen = {}, {n: 11 + i * HEARTBEAT_S / len(lot) for i, n in enumerate(lot)}, {}
    next_beat = {n: i * HEARTBEAT_S / len(lot) for i, n in enumerate(lot)}
    stated: set[str] = set()
    while len(seen) < len(lot) and (now := time.perf_counter() - began) < 11 + HEARTBEAT_S + GIVE_UP_S:
        for node, (source, zones) in lot.items():
            if now >= next_beat[node] and now < stop_at[node]:
                beat(mqtt, node)
                last[node], next_beat[node] = now, next_beat[node] + HEARTBEAT_S
                if node not in stated:
                    state_bays(mqtt, node, source, zones)
                    stated.add(node)
        shown = states()
        at = time.perf_counter() - began
        for node, (source, zones) in lot.items():
            if node not in seen and at > stop_at[node]:
                bays = [shown.get((bay, source), "unknown") for group in zones.values() for bay in group]
                if all(state == "unknown" for state in bays):
                    seen[node] = at
            elif node in stated and 9 < at < stop_at[node]:
                assert all(shown.get((bay, source)) == "free" for group in zones.values() for bay in group), node
        time.sleep(0.05)
    return [{"node": n, "last_heartbeat_s": last[n], "unknown_s": seen.get(n),
             "seconds": seen[n] - last[n] if n in seen else None} for n in lot]


def main() -> int:
    s, lot = stack.state(), nodes()
    mqtt = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="report-silent")
    mqtt.username_pw_set("backend", s["mqtt"]["backend"])
    mqtt.connect("localhost", s["mqtt_port"], keepalive=30)
    mqtt.loop_start()
    rows = [row for _ in range(ROUNDS) for row in one_round(mqtt, lot)]
    mqtt.loop_stop()
    seconds = [r["seconds"] for r in rows if r["seconds"] is not None]
    common.save("e13_silent", {**common.stamp("Report/measurements/e13_silent.py"),
                               "evidence": "failure injection on a throwaway stack", "heartbeat_s": HEARTBEAT_S,
                               "nodes": len(lot), "never": len(rows) - len(seconds),
                               "seconds": common.spread(seconds), "rows": rows})
    print(json.dumps(common.spread(seconds)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
