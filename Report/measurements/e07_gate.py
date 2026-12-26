#!/usr/bin/env python3
"""E7 - the four checks of the gate, and the time from the photo to the barrier.

    python Report/measurements/e07_gate.py        # after e07_photos.py and stack.py up

A stand-in for the two gates of the car lane: it posts each photo of .work/e07/plan.json over HTTP with
its gate's own token, taps the card over MQTT 0.2 s after the upload began, and waits for the platform's
answer: the `open` command on the gate's MQTT topic, or the hold or refusal on the dashboard's
WebSocket. A held vehicle is then released, as a guard would, so that the next one can come.

The photos are public ones with an invented plate drawn on, already chosen so that the plate can be read
(e07_photos.py): what is measured is what the platform decides and how long it takes.
"""

import argparse
import json
import queue
import re
import sys
import threading
import time
from collections import Counter
from datetime import UTC, datetime
from uuid import uuid4

import common
import httpx
import paho.mqtt.client as paho
import stack
from websockets.sync.client import connect

FRAMES = stack.WORK / "e07"
ENTRY, EXIT = "gate-car-in", "gate-car-out"
TAP_AFTER_S = 0.2
CARDS = [f"REP{i:05}" for i in range(24)]
CAR_BAYS = [f"{row}-{i}" for row in ("C1", "C2") for i in range(1, 6)]
EXPECTED = {
    "honest": "open", "swapped_vehicle": "appearance_mismatch", "other_plate": "plate_mismatch",
    "covered_plate": "plate_unreadable", "bare_plate": "plate_unreadable", "two_plates": "plate_unreadable",
    "duplicate_plate": "duplicate_plate", "duplicate_first_out": "open", "duplicate_second_out": "plate_unreadable",
    "card_used_twice": "DUPLICATE_CARD", "card_without_entry": "NO_OPEN_SESSION",
    "exit_camera_silent": "open", "recogniser_stopped": "open",
}
#: Each part can be measured alone; the others then keep the results they have.
PARTS = {
    "visits": common.SINGLE_VISITS,
    "duplicates": ("duplicate_plate",),
    "at_once": ("duplicate_first_out", "duplicate_second_out"),
    "failures": ("exit_camera_silent", "recogniser_stopped"),
    "refusals": ("card_used_twice", "card_without_entry"),
}
#: A photo with the plate of a vehicle that went in less than 30 s ago counts as another photo of that vehicle.
SAME_VEHICLE_S = 30


class Gate:
    def __init__(self) -> None:
        self.s = stack.state()
        self.http = httpx.Client(base_url=self.s["api"], timeout=30)
        self.answers: queue.Queue = queue.Queue()
        self.login()
        self.tokens = {g: self._token(g) for g in (ENTRY, EXIT)}
        self.mqtt = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id="report-gate")
        self.mqtt.username_pw_set("backend", self.s["mqtt"]["backend"])
        self.mqtt.on_message = self._command
        # The backend's own user is used here because it may read every gate's commands.
        self.mqtt.on_connect = lambda c, *_: c.subscribe("spl/v1/gate/+/cmd", qos=1)
        self.mqtt.connect("localhost", self.s["mqtt_port"])
        self.mqtt.loop_start()
        threading.Thread(target=self._dashboard, daemon=True).start()
        threading.Thread(target=self._zone_node, daemon=True).start()
        time.sleep(2)

    def login(self) -> None:
        body = {"username": self.s["admin_username"], "password": self.s["admin_password"]}
        answer = self.http.post("/api/v1/auth/login", json=body).raise_for_status().json()
        self.access = answer["access_token"]
        self.http.headers["Authorization"] = f"Bearer {self.access}"

    def _token(self, gate: str) -> str:
        for args in (["on", gate], ["token", gate]):
            out = stack.compose("exec", "-T", "backend", "python", "-m", "scripts.gate_camera", *args, capture=True)
        return re.findall(r"\b[0-9a-f]{64}\b", out.stdout)[-1]

    def _command(self, _client, _userdata, message) -> None:
        body = json.loads(message.payload)
        self.answers.put({"at": time.perf_counter(), "gate": message.topic.split("/")[3], "answer": body["action"],
                          "reason": body["reason"], "session": body.get("session_id")})

    def _dashboard(self) -> None:
        with connect(f"{self.s['ws']}/ws/admin?token={self.access}", max_size=None) as ws:
            for text in ws:
                event = json.loads(text)
                if event["type"] in ("session_held", "gate_reject"):
                    data = event["data"]
                    self.answers.put({"at": time.perf_counter(), "gate": data["gate_id"],
                                      "answer": "held" if event["type"] == "session_held" else "refused",
                                      "reason": data["reason"], "session": data.get("session_id")})

    def _zone_node(self) -> None:
        """The zone node of the car rows: alive, and every bay free, so that no entry finds the lot full."""
        while True:
            now = datetime.now(UTC).isoformat()
            self.mqtt.publish("spl/v1/node/zone-c-1/health", json.dumps(
                {"node_id": "zone-c-1", "ts": now, "online": True, "fw_version": "report"}), qos=1, retain=True)
            for zone, row in ((6, "C1"), (7, "C2")):
                self.mqtt.publish(f"spl/v1/zone/{zone}/slots", json.dumps({
                    "event_id": str(uuid4()), "node_id": "zone-c-1", "ts": now, "sim": False, "source": "camera",
                    "slots": [{"slot_id": c, "state": "free", "fill_ratio": 0.03, "confidence": 0.9}
                              for c in CAR_BAYS if c.startswith(row)]}), qos=1)
            time.sleep(5)

    def pass_through(self, gate: str, card: str, photo: str | None) -> dict:
        """One vehicle at one gate; the first answer for that gate, and the seconds since the upload began."""
        while not self.answers.empty():
            self.answers.get_nowait()
        start, posted = time.perf_counter(), {}

        def post() -> None:
            answer = self.http.post(
                f"/api/internal/gates/{gate}/captures", data={"event_id": str(uuid4()), "sim": "false"},
                files={"image": ("gate.jpg", (FRAMES / photo).read_bytes(), "image/jpeg")},
                headers={"Authorization": f"Bearer {self.tokens[gate]}"})
            posted.update(status=answer.status_code, s=time.perf_counter() - start)

        sender = threading.Thread(target=post)
        if photo:
            sender.start()
            time.sleep(TAP_AFTER_S)
        self.mqtt.publish(f"spl/v1/gate/{gate}/card", json.dumps({
            "event_id": str(uuid4()), "node_id": gate, "ts": datetime.now(UTC).isoformat(), "sim": False,
            "card_uid": card, "direction": "entry" if gate == ENTRY else "exit"}), qos=1)
        deadline = start + 30
        while True:
            answer = self.answers.get(timeout=max(0.1, deadline - time.perf_counter()))
            if answer["gate"] == gate:
                break
        if photo:
            sender.join()
            if posted["status"] != 200:
                raise RuntimeError(f"the photo of {gate} was refused: {posted}")
        return {"answer": answer["answer"], "reason": answer["reason"], "session": answer["session"],
                "seconds": answer["at"] - start}

    def release(self, session: int) -> None:
        self.http.post(f"/api/v1/sessions/{session}/release", json={"note": "report"}).raise_for_status()
        time.sleep(0.2)

    def close(self, session: int) -> None:
        self.http.patch(f"/api/v1/sessions/{session}", json={"force_close": True}).raise_for_status()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", choices=[*PARTS, []], help="default: all of them")
    parts = parser.parse_args().parts or list(PARTS)
    plan = json.loads((FRAMES / "plan.json").read_text(encoding="utf-8"))
    kept = []
    if parts != list(PARTS):
        again = {scenario for part in parts for scenario in PARTS[part]}
        kept = [r for r in json.loads((common.RESULTS / "e07_gate.json").read_text(encoding="utf-8"))["raw"]
                if r["scenario"] not in again]
    gate = Gate()
    for uid in CARDS:
        if gate.http.post("/api/v1/cards", json={"uid": uid}).status_code not in (200, 201, 409):
            raise RuntimeError(f"card {uid} was refused")
    results, clock, card_no = [], time.perf_counter(), 0
    visits = {s: [v for v in plan["visits"] if v["scenario"] == s] for s in {v["scenario"] for v in plan["visits"]}}
    honest = visits["honest"]

    def next_card() -> str:
        nonlocal card_no
        card_no += 1
        return CARDS[card_no % len(CARDS)]

    def note(scenario: str, step: str, got: dict) -> dict:
        results.append({"scenario": scenario, "step": step, **{k: got[k] for k in ("answer", "reason", "seconds", "session")}})
        return got

    def leave(scenario: str, card: str, photo: str | None) -> None:
        got = note(scenario, "exit", gate.pass_through(EXIT, card, photo))
        if got["answer"] == "held":
            gate.release(got["session"])

    def ordinary() -> None:
        todo = [v for v in plan["visits"] if v["scenario"] in PARTS["visits"]]
        for i, visit in enumerate(todo, 1):
            card = next_card()
            if note(visit["scenario"], "entry", gate.pass_through(ENTRY, card, visit["files"][0]))["answer"] != "open":
                raise RuntimeError(f"entry refused: {visit['name']}")
            leave(visit["scenario"], card, visit["files"][1])
            if i % 20 == 0:
                print(f"{i} of {len(todo)}, {time.perf_counter() - clock:.0f} s", flush=True)
            if i % 100 == 0:
                gate.login()

    def duplicates() -> None:
        """Two cars with one plate inside together, the second in well after the first; both leave."""
        todo = visits["duplicate_plate"]
        first, second = [next_card() for _ in todo], [next_card() for _ in todo]
        for card, visit in zip(first, todo, strict=True):
            note("duplicate_plate", "entry", gate.pass_through(ENTRY, card, visit["files"][0]))
        time.sleep(SAME_VEHICLE_S + 2)
        for card, visit in zip(second, todo, strict=True):
            note("duplicate_plate", "entry", gate.pass_through(ENTRY, card, visit["files"][1]))
        for a, b, visit in zip(first, second, todo, strict=True):
            leave("duplicate_plate", a, visit["files"][2])
            leave("duplicate_plate", b, visit["files"][1])

    def at_once() -> None:
        """The same, but the second car comes seconds after the first."""
        for visit in visits["duplicate_plate"]:
            a, b = next_card(), next_card()
            gate.pass_through(ENTRY, a, visit["files"][0])
            note("duplicate_second_out", "entry", gate.pass_through(ENTRY, b, visit["files"][1]))
            leave("duplicate_first_out", a, visit["files"][2])
            leave("duplicate_second_out", b, visit["files"][1])

    def failures() -> None:
        for before, visit in zip(honest[10:13], honest[13:16], strict=True):
            # A vehicle that leaves normally takes its photo along; none is left over for the next one.
            card = next_card()
            gate.pass_through(ENTRY, card, before["files"][0])
            gate.pass_through(EXIT, card, before["files"][1])
            card = next_card()
            gate.pass_through(ENTRY, card, visit["files"][0])
            leave("exit_camera_silent", card, None)
        inside = [(next_card(), visit) for visit in honest[16:19]]
        for card, visit in inside:
            gate.pass_through(ENTRY, card, visit["files"][0])
        stack.compose("stop", "recognizer", capture=True)
        try:
            for card, visit in inside:
                leave("recogniser_stopped", card, visit["files"][1])
        finally:
            # --wait: with the recogniser still starting, the next photos fail at once and nothing waits for them.
            stack.compose("up", "-d", "--no-build", "--wait", "recognizer", capture=True)

    def refusals() -> None:
        for visit in honest[:10]:
            card = next_card()
            entered = gate.pass_through(ENTRY, card, visit["files"][0])
            note("card_used_twice", "entry", gate.pass_through(ENTRY, card, visit["files"][1]))
            gate.close(entered["session"])
            note("card_without_entry", "exit", gate.pass_through(EXIT, next_card(), visit["files"][1]))

    play = {"visits": ordinary, "duplicates": duplicates, "at_once": at_once, "failures": failures, "refusals": refusals}
    for part in parts:
        play[part]()
        print(f"{part} done, {time.perf_counter() - clock:.0f} s", flush=True)

    log = stack.compose("logs", "--no-color", "--no-log-prefix", "backend", capture=True).stdout
    analysis = [int(m) for m in re.findall(r'"analysis_ms": (\d+)', log)]
    rows = stack.psql("select id, appearance_verdict::text, needs_review from sessions where card_uid like 'REP%'")
    seen = {int(i): (verdict or None, review == "t") for i, verdict, review in rows}
    for r in results:
        if r["step"] == "exit" and r["session"] in seen:
            r["appearance"], r["needs_review"] = seen[r["session"]]
    results = [*kept, *results]
    table = {}
    for scenario, right in EXPECTED.items():
        steps = [r for r in results if r["scenario"] == scenario]
        judged = [r for r in steps if r["step"] == ("entry" if scenario == "card_used_twice" else "exit")]
        said = Counter(r["reason"] if r["answer"] != "open" else "open" for r in judged)
        table[scenario] = {"n": len(judged), "answers": dict(said), "expected": right,
                           "as_expected": common.share(said[right], len(judged)),
                           "opened_with_a_warning": sum(r["answer"] == "open" and r.get("needs_review", False)
                                                        for r in judged),
                           "seconds": common.spread([r["seconds"] for r in judged])}
    released = stack.psql("select exit_hold_reason::text, count(*) from sessions where card_uid like 'REP%' "
                          "and exit_hold_reason is not null group by 1")
    common.save("e07_gate", {
        **common.stamp("Report/measurements/e07_gate.py"), "evidence": "public photos with an invented plate drawn on",
        "parts_measured_now": parts, "prepared": plan["prepared"], "tap_after_s": TAP_AFTER_S, "scenarios": table,
        "photo_to_open_s": {step: common.spread(s) for step, s in common.opening_times(results).items()},
        "analysis_ms": common.spread(analysis), "holds_in_database": dict(released),
        "raw": results,
    })
    print(json.dumps({k: (v["n"], v["answers"]) for k, v in table.items()}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
