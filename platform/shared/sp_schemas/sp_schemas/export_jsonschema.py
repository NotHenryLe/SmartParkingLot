"""Emit JSON Schema for the consumers that cannot import Python.

    python -m sp_schemas.export_jsonschema [outdir]

ESP32 firmware and the Unity SimBridge cannot pip-install a Pydantic package,
so they get generated JSON Schemas instead: quicktype / NJsonSchema for C# DTOs,
and a committed schema the firmware's serialiser is unit-tested against.

CI regenerates these and fails on a diff (doc 06 section 3). Without that gate
the contract is a suggestion.
"""

import json
import sys
from pathlib import Path

from . import mqtt

#: Only wire payloads are exported. REST models reach the frontend through
#: OpenAPI, which carries route information a bare schema would lose.
EXPORTED: dict[str, type] = {
    "gate_event": mqtt.GateEvent,
    "gate_card": mqtt.CardEvent,
    "gate_cmd": mqtt.GateCommand,
    "gate_status": mqtt.GateStatus,
    "zone_slots": mqtt.ZoneSlots,
    "zone_config": mqtt.ZoneConfig,
    "sensor_readings": mqtt.SensorReadings,
    "node_health": mqtt.NodeHealth,
    "node_cmd": mqtt.NodeCommand,
    "slot_state": mqtt.SlotStateMsg,
    "board_display": mqtt.BoardDisplay,
}

DEFAULT_OUTDIR = Path(__file__).resolve().parents[2] / "schemas"


def export(outdir: Path) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, model in EXPORTED.items():
        schema = model.model_json_schema(mode="serialization")
        schema["$id"] = f"https://smartparkinglot.local/schemas/{name}.json"
        schema["title"] = model.__name__
        path = outdir / f"{name}.json"
        # sort_keys so the output is byte-stable and the CI diff is meaningful.
        path.write_text(
            json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        written.append(path)
    return written


def main() -> int:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTDIR
    written = export(outdir)
    for path in written:
        print(f"wrote {path}")
    print(f"{len(written)} schemas -> {outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
