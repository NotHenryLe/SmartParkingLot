"""Closed vocabularies. Every string constant in the system lives here.

Adding a value here is a schema change: it propagates to the backend, the edge
nodes, the generated TypeScript and the generated JSON Schemas at once.
"""

from enum import StrEnum


class SlotState(StrEnum):
    """Doc 01 §5.2. UNKNOWN is a first-class state, never a missing value."""

    FREE = "free"
    OCCUPIED = "occupied"
    UNKNOWN = "unknown"


class Source(StrEnum):
    """Doc 06 §4.2 / AD-3. The discriminator that makes requirement #5 a SQL query.

    Neither source ever overwrites the other in ``slot_events``.
    """

    CAMERA = "camera"
    ULTRASONIC = "ultrasonic"
    MANUAL = "manual"
    GROUND_TRUTH = "ground_truth"


class PrimarySource(StrEnum):
    """Which sensing source decides the *displayed* state for a slot (FR-7.5)."""

    CAMERA = "camera"
    ULTRASONIC = "ultrasonic"


class NodeKind(StrEnum):
    GATE = "gate"
    ZONE = "zone"
    SONAR = "sonar"
    BOARD = "board"


class SessionStatus(StrEnum):
    """Doc 01 §5.1."""

    PENDING = "pending"
    OPEN = "open"
    CLOSED = "closed"
    ABANDONED = "abandoned"
    FORCE_CLOSED = "force_closed"


class CardStatus(StrEnum):
    AVAILABLE = "available"
    IN_USE = "in_use"
    BLOCKED = "blocked"
    LOST = "lost"


class CardKind(StrEnum):
    """GUEST is dispensed at entry and returned at exit (doc 01 AD-8).
    REGISTERED is bound permanently to one vehicle."""

    GUEST = "guest"
    REGISTERED = "registered"


class FeeMode(StrEnum):
    """FLAT charges per visit; BLOCK is the original per-hour model, retained."""

    FLAT = "flat"
    BLOCK = "block"


class NightBasis(StrEnum):
    """Which moment decides whether the night rate applies."""

    ENTRY = "entry"
    EXIT = "exit"
    OVERLAP = "overlap"


class VehicleClass(StrEnum):
    """Doc 02 section 4.1 as amended 2026-09-09.

    Orthogonal to VehicleType. The gate LANE determines this physically, so it is
    known even when type classification fails or ANPR returns nothing at all. It
    drives lane, slot compatibility and tariff - it has no role in plate parsing.
    """

    MOTORBIKE = "motorbike"
    CAR = "car"


class VehicleType(StrEnum):
    """Doc 02 section 4.1 - twelve classes since 2026-09-09. OTHER is mandatory."""

    # Cars
    SEDAN = "sedan"
    SUV_CROSSOVER = "suv_crossover"
    HATCHBACK = "hatchback"
    PICKUP = "pickup"
    VAN_MINIBUS = "van_minibus"
    TRUCK = "truck"
    # Motorbikes
    SCOOTER = "scooter"
    UNDERBONE = "underbone"
    MANUAL_MOTO = "manual_moto"
    BIG_BIKE = "big_bike"
    ELECTRIC_MOTO = "electric_moto"
    OTHER = "other"


#: OTHER maps to None on purpose: it is a member of both taxonomies, so it names
#: no class and can never contradict one.
VEHICLE_TYPE_CLASS: dict[VehicleType, VehicleClass | None] = {
    VehicleType.SEDAN: VehicleClass.CAR,
    VehicleType.SUV_CROSSOVER: VehicleClass.CAR,
    VehicleType.HATCHBACK: VehicleClass.CAR,
    VehicleType.PICKUP: VehicleClass.CAR,
    VehicleType.VAN_MINIBUS: VehicleClass.CAR,
    VehicleType.TRUCK: VehicleClass.CAR,
    VehicleType.SCOOTER: VehicleClass.MOTORBIKE,
    VehicleType.UNDERBONE: VehicleClass.MOTORBIKE,
    VehicleType.MANUAL_MOTO: VehicleClass.MOTORBIKE,
    VehicleType.BIG_BIKE: VehicleClass.MOTORBIKE,
    VehicleType.ELECTRIC_MOTO: VehicleClass.MOTORBIKE,
    VehicleType.OTHER: None,
}


class ColorName(StrEnum):
    """Doc 02 §4.2 — fixed eleven-class taxonomy.

    white/silver/grey/black stay distinct on purpose: they are ~75 % of
    Vietnamese cars and the hardest to separate, so merging them would hide
    exactly the errors the report needs to measure.
    """

    WHITE = "white"
    BLACK = "black"
    SILVER = "silver"
    GREY = "grey"
    RED = "red"
    BLUE = "blue"
    GREEN = "green"
    YELLOW = "yellow"
    ORANGE = "orange"
    BROWN_BEIGE = "brown_beige"
    OTHER = "other"


class Direction(StrEnum):
    ENTRY = "entry"
    EXIT = "exit"


class LotFeatureKind(StrEnum):
    """A non-parking feature drawn on the lot plan (spec 2026-09-15 section 3.1).

    PLAZA, ROAD and AISLE are closed areas. LANE (spec 2026-09-19 section 2.2) is
    a traffic lane's centre line: its points are an open path in driving order.
    """

    PLAZA = "plaza"
    ROAD = "road"
    AISLE = "aisle"
    LANE = "lane"


class PlateLineType(StrEnum):
    SINGLE = "single"
    DOUBLE = "double"


class PlateBgClass(StrEnum):
    """Doc 03 §2 / CON-1 — plate background encodes the vehicle category."""

    WHITE = "white"
    YELLOW = "yellow"
    BLUE = "blue"
    RED = "red"
    OTHER = "other"


class GateAction(StrEnum):
    OPEN = "open"
    CLOSE = "close"
    HOLD = "hold"


class BarrierState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    MOVING = "moving"
    FAULT = "fault"


class LinkConfidence(StrEnum):
    """Doc 01 §5.3. A temporal heuristic, labelled as one."""

    HIGH = "high"
    LOW = "low"


class UserRole(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertKind(StrEnum):
    NODE_OFFLINE = "node_offline"
    CAMERA_DEGRADED = "camera_degraded"
    DUPLICATE_CARD = "duplicate_card"
    CARD_BLOCKED = "card_blocked"
    CARD_NOT_RETURNED = "card_not_returned"
    PLATE_MISMATCH = "plate_mismatch"
    REJECTED_FULL = "rejected_full"
    UNKNOWN_CARD = "unknown_card"
    LINK_AMBIGUOUS = "link_ambiguous"
    SESSION_ABANDONED = "session_abandoned"
    #: A registered tag presented at entry on a vehicle whose plate is not the
    #: tag's (spec 2026-09-17 section 3.3). A WARNING: the barrier still opens.
    TAG_VEHICLE_MISMATCH = "tag_vehicle_mismatch"
    #: Plan 4d: gate integration. Every value fits the VARCHAR(32) column.
    PLATE_UNREADABLE = "plate_unreadable"
    ENTRY_PLATE_UNREADABLE = "entry_plate_unreadable"
    APPEARANCE_MISMATCH = "appearance_mismatch"
    EXIT_CAMERA_OUTAGE = "exit_camera_outage"
    GATE_UNREADABLE_STREAK = "gate_unreadable_streak"
    #: Plan 5a: a plate entered while a session with it is still inside.
    DUPLICATE_PLATE = "duplicate_plate"
    #: Plan 5c: a card tapped without a photo while another vehicle is held.
    CARD_WHILE_HELD = "card_while_held"
    #: Plan 5c: a vehicle went in without a photo that was analysed, so with no plate to check
    #: at the exit.
    ENTRY_CAMERA_OUTAGE = "entry_camera_outage"


class RejectReason(StrEnum):
    """Machine-readable rejection codes surfaced at the gate and in alerts."""

    DUPLICATE_CARD = "DUPLICATE_CARD"
    CARD_BLOCKED = "CARD_BLOCKED"
    CARD_UNKNOWN = "CARD_UNKNOWN"
    LOT_FULL = "LOT_FULL"
    NO_OPEN_SESSION = "NO_OPEN_SESSION"
    PLATE_MISMATCH = "PLATE_MISMATCH"
    #: Plan 5c: a card tapped without a photo while another vehicle is held.
    VEHICLE_HELD = "VEHICLE_HELD"


class QualityCheck(StrEnum):
    """Plan 4c: what the backend measures an image, a vehicle or a plate against."""

    PLATE_WIDTH_PX = "plate_width_px"
    PLATE_SHARPNESS = "plate_sharpness"
    PLATE_BRIGHTNESS = "plate_brightness"
    PLATE_TILT_DEG = "plate_tilt_deg"
    VEHICLE_TRUNCATED = "vehicle_truncated"
    VEHICLE_AREA_FRAC = "vehicle_area_frac"
    IMAGE_SHORT_SIDE_PX = "image_short_side_px"


class CheckStatus(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class ConfidenceLevel(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class VehicleView(StrEnum):
    FRONT = "front"
    REAR = "rear"
    SIDE = "side"
    UNKNOWN = "unknown"


class AppearanceVerdict(StrEnum):
    MATCH = "match"
    UNCERTAIN = "uncertain"
    MISMATCH = "mismatch"
    UNKNOWN = "unknown"


class PlateIssue(StrEnum):
    """Plan 4d: why a capture's plate could not be read."""

    NO_PLATE = "no_plate"
    PLATE_TOO_SMALL = "plate_too_small"
    PLATE_BLURRY = "plate_blurry"
    PLATE_TOO_DARK = "plate_too_dark"
    PLATE_OVEREXPOSED = "plate_overexposed"
    PLATE_TILTED = "plate_tilted"
    #: Plan 5b, a gate's photo: no plate sat on a vehicle, or two numbers did.
    PLATE_NOT_ON_VEHICLE = "plate_not_on_vehicle"
    SEVERAL_PLATES = "several_plates"
    INFERENCE_FAILED = "inference_failed"


class PlateSource(StrEnum):
    OCR = "ocr"
    MANUAL = "manual"


class ExitHoldReason(StrEnum):
    PLATE_MISMATCH = "plate_mismatch"
    PLATE_UNREADABLE = "plate_unreadable"
    #: Plan 5a: the plates match but the vehicle does not.
    APPEARANCE_MISMATCH = "appearance_mismatch"
    DUPLICATE_PLATE = "duplicate_plate"


class ExitVerdict(StrEnum):
    """Plan 5a: the guard's answer about a vehicle at the exit."""

    RIGHT_VEHICLE = "right_vehicle"
    WRONG_VEHICLE = "wrong_vehicle"


class DuplicateOutcome(StrEnum):
    """Plan 5a: what a person found when settling two sessions with one plate."""

    STALE_SESSION = "stale_session"
    MISREAD = "misread"
    COPIED_PLATE = "copied_plate"
    BOTH_RIGHT = "both_right"


class GateCheck(StrEnum):
    """Plan 5a: which gate check the false-alarm counts are about."""

    PLATE_MISMATCH = "plate_mismatch"
    PLATE_UNREADABLE = "plate_unreadable"
    APPEARANCE = "appearance"
    DUPLICATE_PLATE = "duplicate_plate"


class DetectionOrigin(StrEnum):
    CAMERA = "camera"
    UPLOAD = "upload"


class RecognitionField(StrEnum):
    PLATE = "plate"
    VEHICLE_CLASS = "vehicle_class"
    VEHICLE_TYPE = "vehicle_type"
    COLOR = "color"
