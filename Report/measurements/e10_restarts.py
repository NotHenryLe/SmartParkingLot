#!/usr/bin/env python3
"""E10 - what is lost when a part of the platform restarts; E12 - the start from nothing, and the memory.

    python Report/measurements/e10_restarts.py [--before]        # after stack.py up

E10: a stand-in for the nodes of a car row publishes a camera reading and an ultrasonic reading of a bay in
turn, four a second, over MQTT at QoS 1. After five seconds one container is restarted, or killed without a
warning and started again. An event counts as stored when its event_id is in slot_events afterwards. The
stand-in keeps what it could not send while the broker is away and sends it after reconnecting. Each part is
restarted five times. --before measures the platform before its corrections and leaves out E12.
E12: every container is stopped and started again three times, and the clock runs until the API answers
with the lot's availability; the memory is what Docker reports for each container.
"""

import argparse
import json
import subprocess
import time
from datetime import UTC, datetime
from uuid import uuid4

import common
import httpx
import paho.mqtt.client as paho
import stack

#: what is restarted -> its container and how
PARTS = {"backend": ("backend", "restart"), "backend killed": ("backend", "kill"), "mosquitto": ("mosquitto", "restart"),
         "redis": ("redis", "restart"), "db": ("db", "restart")}
RUNS, EVERY_S, BEFORE_S, TOTAL_S, SETTLE_S, STARTS = 5, 0.25, 5, 30, 30, 3
SERVICES = ("mosquitto", "db", "redis", "backend", "recognizer")


def reading(number: int) -> tuple[str, str, dict]:
    """The camera and the ultrasonic sensor in turn; each says occupied and free in turn."""
    event = {"event_id": str(uuid4()), "ts": datetime.now(UTC).isoformat(), "sim": False}
    state = "occupied" if number // 2 % 2 else "free"
    if number % 2:
        return "ultrasonic", "spl/v1/sensor/sonar-c1/readings", {
            **event, "node_id": "sonar-c1",
            "readings": [{"slot_id": "C1-1", "sensor_index": 0, "distance_mm": 900, "raw_state": state}]}
    return "camera", "spl/v1/zone/6/slots", {
        **event, "node_id": "zone-c-1", "source": "camera",
        "slots": [{"slot_id": "C1-1", "state": state, "fill_ratio": 0.5, "confidence": 0.9}]}


def interrupt(name: str) -> subprocess.Popen:
    container, how = PARTS[name]
    container = f"{stack.PROJECT}-{container}-1"
    command = f"docker restart {container}" if how == "restart" else f"docker kill {container} && docker start {container}"
    return subprocess.Popen(command, shell=True, stdout=subprocess.DEVNULL)


def stored(events: list[str]) -> set[str]:
    ids = ",".join(f"'{e}'" for e in events)
    return {row[0] for row in stack.psql(f"select event_id::text from slot_events where event_id::text in ({ids})")}


def restart(s: dict, mqtt: paho.Client, part: str) -> dict:
    sent, began, down, process = [], time.perf_counter(), None, None
    while (now := time.perf_counter() - began) < TOTAL_S:
        if process is None and now >= BEFORE_S:
            down = now
            process = interrupt(part)
        source, topic, message = reading(len(sent))
        mqtt.publish(topic, json.dumps(message), qos=1)
        sent.append((message["event_id"], source, now))
        time.sleep(EVERY_S)
    process.wait()
    # The queue is worked through after the return: look until nothing is missing, or for SETTLE_S.
    until = time.perf_counter() + SETTLE_S
    while (missing := {e for e, _, _ in sent} - stored([e for e, _, _ in sent])) and time.perf_counter() < until:
        time.sleep(2)
    lost = [(source, at) for e, source, at in sent if e in missing]
    times = [at for _, at in lost]
    health = httpx.get(s["api"] + "/health", timeout=10).status_code
    return {"part": part, "sent": len(sent), "stored": len(sent) - len(lost), "lost": len(lost),
            "lost_by_source": {name: sum(source == name for source, _ in lost) for name in ("camera", "ultrasonic")},
            "restart_at_s": down, "first_lost_at_s": min(times, default=None), "last_lost_at_s": max(times, default=None),
            "gap_s": max(times) - min(times) + EVERY_S if times else 0.0, "health_after": health}


def memory() -> dict:
    names = [f"{stack.PROJECT}-{part}-1" for part in SERVICES]
    out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.MemUsage}}", *names],
                         text=True, capture_output=True, check=True).stdout
    units = {"KiB": 1 / 1024, "MiB": 1.0, "GiB": 1024.0}
    used = {}
    for line in out.splitlines():
        name, usage = line.split("|")
        figure = usage.split("/")[0].strip()
        used[name.removeprefix(f"{stack.PROJECT}-").removesuffix("-1")] = float(figure[:-3]) * units[figure[-3:]]
    return used


def start(s: dict) -> float:
    stack.compose("stop", *SERVICES, capture=True)
    began = time.perf_counter()
    stack.compose("up", "-d", "--no-build", *SERVICES, capture=True)
    while time.perf_counter() - began < 300:
        try:
            if httpx.get(s["api"] + "/api/public/availability", timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    ready = time.perf_counter() - began
    stack.compose("up", "-d", "--no-build", "--wait", *SERVICES, capture=True)
    return ready


def start_and_memory(s: dict, used: dict) -> int:
    starts = [start(s) for _ in range(STARTS)]
    common.save("e12_start_and_memory", {
        **common.stamp("Report/measurements/e10_restarts.py"), "evidence": "throwaway stack on the development PC",
        "start_s": starts, "memory_mib": used, "memory_total_mib": sum(used.values())})
    print(json.dumps({"start_s": starts, "memory_mib": used}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--before", action="store_true")
    parser.add_argument("--start", action="store_true", help="E12 alone")
    args = parser.parse_args()
    before = args.before
    s = stack.state()
    if args.start:
        return start_and_memory(s, memory())
    mqtt = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="report-zone", clean_session=False)
    mqtt.username_pw_set("backend", s["mqtt"]["backend"])
    mqtt.reconnect_delay_set(1, 2)
    mqtt.connect("localhost", s["mqtt_port"], keepalive=5)
    mqtt.loop_start()
    used = memory()
    restarts = []
    for part in PARTS:
        for _ in range(RUNS):
            restarts.append(restart(s, mqtt, part))
            print(json.dumps(restarts[-1]), flush=True)
    mqtt.loop_stop()
    base = common.stamp("Report/measurements/e10_restarts.py")
    common.save("before/e10_restarts" if before else "e10_restarts",
                {**base, "evidence": "failure injection on a throwaway stack", "every_s": EVERY_S, "runs": RUNS,
                 "restarts": restarts})
    return 0 if before else start_and_memory(s, used)


if __name__ == "__main__":
    raise SystemExit(main())
