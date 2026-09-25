"""Per-class availability - spec 2026-09-15 section 3.4.

summarise() is the pure half of build_snapshot(): it receives the rows the
query returns and nothing else, so the counting rules are tested without a
database.
"""

from datetime import UTC, datetime
from types import SimpleNamespace as Row

from sp_schemas.mqtt import BoardDisplay, BoardZone

from app.services.availability import board_display, summarise

NOW = datetime(2026, 9, 15, 3, 0, tzinfo=UTC)
M1 = Row(id=1, name="Finger M1", map_label="M1", accepts="motorbike")
C1 = Row(id=6, name="Row C1", map_label="C1", accepts="car")


def slot_row(code, zone, state):
    """One (Slot, SlotStateRow | None, Zone) tuple, as build_snapshot's query yields."""
    return (Row(code=code, accepts=zone.accepts), Row(state=state) if state else None, zone)


ROWS = [
    slot_row("M1-01", M1, "free"),
    slot_row("M1-02", M1, "occupied"),
    slot_row("M1-03", M1, "unknown"),
    slot_row("M1-04", M1, None),
    slot_row("C1-1", C1, "free"),
]


def test_counts_are_split_by_vehicle_class():
    classes = {c["vehicle_class"]: c for c in summarise(ROWS, NOW)["classes"]}
    assert classes["motorbike"] == {
        "vehicle_class": "motorbike", "total": 4, "free": 1, "occupied": 1, "unknown": 2
    }
    assert classes["car"] == {
        "vehicle_class": "car", "total": 1, "free": 1, "occupied": 0, "unknown": 0
    }


def test_unknown_and_missing_state_are_never_free():
    payload = summarise(ROWS, NOW)
    assert (payload["free"], payload["unknown"]) == (2, 2)


def test_totals_are_the_sum_of_the_classes():
    payload = summarise(ROWS, NOW)
    for key in ("total", "free", "occupied", "unknown"):
        assert payload[key] == sum(c[key] for c in payload["classes"])


def test_classes_come_in_vehicle_class_order():
    assert [c["vehicle_class"] for c in summarise(ROWS, NOW)["classes"]] == ["motorbike", "car"]


def test_zones_carry_their_label_and_class():
    zones = {z["id"]: z for z in summarise(ROWS, NOW)["zones"]}
    assert (zones[1]["label"], zones[1]["accepts"]) == ("M1", "motorbike")
    assert (zones[6]["label"], zones[6]["accepts"], zones[6]["free"]) == ("C1", "car", 1)


def test_board_display_keeps_its_mqtt_shape():
    """BoardDisplay forbids unknown fields, so the API-only additions must be
    projected away before the retained board topic is published."""
    display = board_display(summarise(ROWS, NOW))
    assert isinstance(display, BoardDisplay)
    for zone in display.model_dump()["zones"]:
        assert set(zone) == set(BoardZone.model_fields)


def test_an_empty_lot_counts_nothing():
    payload = summarise([], NOW)
    counts = {key: payload[key] for key in ("total", "free", "occupied", "unknown")}
    assert counts == {"total": 0, "free": 0, "occupied": 0, "unknown": 0}
    assert (payload["zones"], payload["classes"], payload["slots"]) == ([], [], [])
    assert (payload["updated_at"], payload["stale"]) == (NOW.isoformat(), False)


def test_a_class_with_no_bays_is_absent_rather_than_zero():
    """session_rules.free_for_class then falls back to the lot-wide count for
    it: a known behaviour, listed in the 2b follow-ups."""
    payload = summarise([slot_row("M1-01", M1, "free")], NOW)
    assert [entry["vehicle_class"] for entry in payload["classes"]] == ["motorbike"]
