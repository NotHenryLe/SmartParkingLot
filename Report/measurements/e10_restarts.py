#!/usr/bin/env python3
"""E10 - what is lost when a part of the platform restarts; E12 - the start from nothing, and the memory.

    python Report/measurements/e10_restarts.py        # after stack.py up

E10: a stand-in for a zone node publishes two slot events a second over MQTT at QoS 1. After ten seconds
one container is restarted. An event counts as stored when its event_id is in slot_events afterwards.
The stand-in keeps what it could not send while the broker is away and sends it after reconnecting.
E12: every container is stopped and started again three times, and the clock runs until the API answers
with the lot's availability; the memory is what Docker reports for each container.
"""

import json
import time
from datetime import UTC, datetime
from uuid import uuid4

import common
import httpx
import paho.mqtt.client as paho
import stack

PARTS, EVERY_S, BEFORE_S, TOTAL_S, STARTS = ("backend", "mosquitto", "redis", "db"), 0.5, 10, 50, 3
SERVICES = ("mosquitto", "db", "redis", "backend", "recognizer")


def restart(s: dict, mqtt: paho.Client, part: str) -> dict:
    sent, began, down = [], time.perf_counter(), None
    process = None
    while (now := time.perf_counter() - began) < TOTAL_S:
        if process is None and now >= BEFORE_S:
            down = now
            process = stack_restart(part)
        event = str(uuid4())
        mqtt.publish("spl/v1/zone/6/slots", json.dumps({
            "event_id": event, "node_id": "zone-c-1", "ts": datetime.now(UTC).isoformat(), "sim": False,
            "source": "camera", "slots": [{"slot_id": "C1-1", "state": "occupied" if len(sent) % 2 else "free",
                                           "fill_ratio": 0.5, "confidence": 0.9}]}), qos=1)
        sent.append((event, now))
        time.sleep(EVERY_S)
    process.wait()
    time.sleep(5)
    ids = ",".join(f"'{e}'" for e, _ in sent)
    stored = {row[0] for row in stack.psql(f"select event_id::text from slot_events where event_id::text in ({ids})")}
    lost = [at for e, at in sent if e not in stored]
    health = httpx.get(s["api"] + "/health", timeout=10).status_code
    return {"part": part, "sent": len(sent), "stored": len(sent) - len(lost), "lost": len(lost),
            "restart_at_s": down, "first_lost_at_s": min(lost, default=None), "last_lost_at_s": max(lost, default=None),
            "gap_s": max(lost) - min(lost) + EVERY_S if lost else 0.0, "health_after": health}


def stack_restart(part: str):
    import subprocess

    return subprocess.Popen(["docker", "restart", f"{stack.PROJECT}-{part}-1"], stdout=subprocess.DEVNULL)


def memory() -> dict:
    import subprocess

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


def main() -> int:
    s = stack.state()
    used = memory()
    mqtt = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="report-zone", clean_session=False)
    mqtt.username_pw_set("backend", s["mqtt"]["backend"])
    mqtt.reconnect_delay_set(1, 2)
    mqtt.connect("localhost", s["mqtt_port"], keepalive=5)
    mqtt.loop_start()
    restarts = []
    for part in PARTS:
        restarts.append(restart(s, mqtt, part))
        print(json.dumps(restarts[-1]), flush=True)
    mqtt.loop_stop()
    starts = [start(s) for _ in range(STARTS)]
    base = common.stamp("Report/measurements/e10_restarts.py")
    common.save("e10_restarts", {**base, "evidence": "failure injection on a throwaway stack", "every_s": EVERY_S,
                                 "restarts": restarts})
    common.save("e12_start_and_memory", {**base, "evidence": "throwaway stack on the development PC",
                                         "start_s": starts, "memory_mib": used, "memory_total_mib": sum(used.values())})
    print(json.dumps({"start_s": starts, "memory_mib": used}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
