#!/usr/bin/env python3
"""One visit of E7 whose swapped car is held, left unanswered for the screenshot of the review queue.

    platform/.venv/Scripts/python.exe Report/measurements/held_visit.py [name of the visit]

Run it with the mock stopped: it switches the cameras of the two car lanes on.
"""

import sys
import time

import e07_gate

NAME = sys.argv[1] if len(sys.argv) > 1 else "swapped_vehicle-033"

gate = e07_gate.Gate()
card = f"SHOT{int(time.time()) % 100000}"
gate.http.post("/api/v1/cards", json={"uid": card}).raise_for_status()
print("entry", gate.pass_through(e07_gate.ENTRY, card, f"{NAME}-in.jpg"))
print("exit", gate.pass_through(e07_gate.EXIT, card, f"{NAME}-out.jpg"))
