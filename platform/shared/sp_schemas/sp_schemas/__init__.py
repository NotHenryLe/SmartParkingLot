"""sp_schemas - the Smart Parking Lot contract.

A payload shape is defined exactly once, here, as a Pydantic v2 model, and
propagates outward (doc 06 section 3):

    sp_schemas
      |-> backend       : MQTT parsing AND FastAPI response models
      |-> edge nodes    : pip install -e, so a node cannot publish a bad payload
      |-> frontend      : /openapi.json -> openapi-typescript -> types/api.d.ts
      |-> firmware/Unity: export_jsonschema.py -> shared/schemas/*.json

Never hand-write a duplicate of anything in here.
"""

from .colours import COMPATIBLE_COLOURS, colours_compatible
from .enums import (
    VEHICLE_TYPE_CLASS,
    AlertKind,
    AlertSeverity,
    AppearanceVerdict,
    BarrierState,
    CardKind,
    CardStatus,
    CheckStatus,
    ColorName,
    ConfidenceLevel,
    DetectionOrigin,
    Direction,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    FeeMode,
    GateAction,
    GateCheck,
    LinkConfidence,
    LotFeatureKind,
    NightBasis,
    NodeKind,
    PlateBgClass,
    PlateIssue,
    PlateLineType,
    PlateSource,
    PrimarySource,
    QualityCheck,
    RecognitionField,
    RejectReason,
    SessionStatus,
    SlotState,
    Source,
    UserRole,
    VehicleClass,
    VehicleType,
    VehicleView,
)
from .ids import uuid7
from .mqtt import (
    BoardDisplay,
    BoardSlot,
    BoardZone,
    CardEvent,
    Envelope,
    GateCommand,
    GateEvent,
    GateStatus,
    NodeCommand,
    NodeHealth,
    SensorReading,
    SensorReadings,
    SlotConfig,
    SlotObservation,
    SlotStateMsg,
    ZoneConfig,
    ZoneSlots,
)
from .plate import (
    correct_positional,
    format_plate,
    is_valid_plate,
    normalise_plate,
    plates_match,
)

__version__ = "1.0.0"

SCHEMA_VERSION = 1

__all__ = [
    "SCHEMA_VERSION",
    "__version__",
    # enums
    "VEHICLE_TYPE_CLASS",
    "AlertKind",
    "AlertSeverity",
    "BarrierState",
    "CardKind",
    "CardStatus",
    "AppearanceVerdict",
    "CheckStatus",
    "ColorName",
    "ConfidenceLevel",
    "DetectionOrigin",
    "Direction",
    "DuplicateOutcome",
    "ExitHoldReason",
    "ExitVerdict",
    "FeeMode",
    "GateAction",
    "GateCheck",
    "LinkConfidence",
    "LotFeatureKind",
    "NightBasis",
    "NodeKind",
    "PlateBgClass",
    "PlateLineType",
    "QualityCheck",
    "PlateIssue",
    "PlateSource",
    "RecognitionField",
    "PrimarySource",
    "RejectReason",
    "SessionStatus",
    "SlotState",
    "Source",
    "UserRole",
    "VehicleClass",
    "VehicleType",
    "VehicleView",
    # mqtt
    "BoardDisplay",
    "BoardSlot",
    "BoardZone",
    "CardEvent",
    "Envelope",
    "GateCommand",
    "GateEvent",
    "GateStatus",
    "NodeCommand",
    "NodeHealth",
    "SensorReading",
    "SensorReadings",
    "SlotConfig",
    "SlotObservation",
    "SlotStateMsg",
    "ZoneConfig",
    "ZoneSlots",
    # helpers
    "uuid7",
    "COMPATIBLE_COLOURS",
    "colours_compatible",
    "correct_positional",
    "format_plate",
    "is_valid_plate",
    "normalise_plate",
    "plates_match",
]
