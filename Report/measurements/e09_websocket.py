#!/usr/bin/env python3
"""E9 - from a slot event on MQTT to the screens, with 1, 10 and 50 clients connected.

    python Report/measurements/e09_websocket.py        # after stack.py up

A bay changes between free and occupied five times a second. The clock starts when the event is
published and stops when a client holds the message that carries the change: the public board's
availability with the new state of that bay. Both ends run on the same machine, so no network is in it.
"""

import asyncio
import json
import time
from datetime import UTC, datetime
from uuid import uuid4

import common
import paho.mqtt.client as paho
import stack
import websockets

CLIENTS, CHANGES, EVERY_S, BAY, ZONE = (1, 10, 50), 100, 0.2, "C1-1", 6


async def measure(s: dict, mqtt: paho.Client, clients: int) -> dict:
    sent: list[tuple[str, float]] = []
    seen: list[dict[int, float]] = [{} for _ in range(clients)]
    ready = asyncio.Event()
    waiting = clients

    async def screen(index: int) -> None:
        nonlocal waiting
        async with websockets.connect(f"{s['ws']}/ws/public/availability", max_size=None) as ws:
            await ws.recv()
            waiting -= 1
            if waiting == 0:
                ready.set()
            async for text in ws:
                at, body = time.perf_counter(), json.loads(text)
                state = next((b["state"] for b in body.get("data", body).get("slots", []) if b["code"] == BAY), None)
                # The newest change this message can carry: the last one sent with this state.
                for number in range(len(sent) - 1, -1, -1):
                    if sent[number][0] == state:
                        seen[index].setdefault(number, at - sent[number][1])
                        break

    tasks = [asyncio.create_task(screen(i)) for i in range(clients)]
    await ready.wait()
    await asyncio.sleep(1)
    for number in range(CHANGES):
        state = "occupied" if number % 2 == 0 else "free"
        payload = json.dumps({
            "event_id": str(uuid4()), "node_id": "zone-c-1", "ts": datetime.now(UTC).isoformat(), "sim": False,
            "source": "camera", "slots": [{"slot_id": BAY, "state": state, "fill_ratio": 0.8 if number % 2 == 0 else 0.02,
                                           "confidence": 0.9}]})
        sent.append((state, time.perf_counter()))
        mqtt.publish(f"spl/v1/zone/{ZONE}/slots", payload, qos=1)
        await asyncio.sleep(EVERY_S)
    await asyncio.sleep(2)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    times = [t * 1000 for one in seen for t in one.values()]
    return {"clients": clients, "changes": CHANGES, "expected": clients * CHANGES, "received": len(times),
            "ms": common.spread(times)}


async def run() -> None:
    s = stack.state()
    mqtt = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="report-zone")
    mqtt.username_pw_set("backend", s["mqtt"]["backend"])
    mqtt.connect("localhost", s["mqtt_port"])
    mqtt.loop_start()
    mqtt.publish("spl/v1/node/zone-c-1/health", json.dumps({
        "node_id": "zone-c-1", "ts": datetime.now(UTC).isoformat(), "online": True, "fw_version": "report"}), qos=1)
    out = [await measure(s, mqtt, n) for n in CLIENTS]
    common.save("e09_websocket", {**common.stamp("Report/measurements/e09_websocket.py"),
                                  "evidence": "timing on the development PC", "every_s": EVERY_S, "runs": out})
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(run())
