"""SQLModel tables. Importing this package registers every table on
SQLModel.metadata, which is what Alembic and the seed script rely on.
"""

from .core import (
    Alert,
    AuditLog,
    Card,
    FeePolicy,
    GateStatusRow,
    LotFeature,
    Node,
    ParkingSession,
    Slot,
    SlotStateRow,
    User,
    Vehicle,
    Zone,
)
from .duplicates import DuplicatePlateCase
from .recognition import Recognition, RecognitionSettingsRow
from .timeseries import Detection, NodeHealthRow, SensorReadingRow, SlotEvent

#: Converted to hypertables in migration 0001, with the retention policies of
#: doc 06 section 4.2.
HYPERTABLES: dict[str, str] = {
    "slot_events": "ts",
    "sensor_readings": "ts",
    "detections": "ts",
    "node_health": "ts",
}

RETENTION_DAYS: dict[str, int] = {
    "sensor_readings": 30,
    "node_health": 30,
    "slot_events": 365,
    "detections": 365,
    # sessions: never. It is not a hypertable and has no retention policy.
}

__all__ = [
    "Alert",
    "AuditLog",
    "Card",
    "Detection",
    "DuplicatePlateCase",
    "FeePolicy",
    "GateStatusRow",
    "LotFeature",
    "Node",
    "NodeHealthRow",
    "ParkingSession",
    "Recognition",
    "RecognitionSettingsRow",
    "SensorReadingRow",
    "Slot",
    "SlotEvent",
    "SlotStateRow",
    "User",
    "Vehicle",
    "Zone",
    "HYPERTABLES",
    "RETENTION_DAYS",
]
