"""Every REST request and response model - doc 06 section 6.1.

These are the same Pydantic models FastAPI uses as response_model, so the
emitted /openapi.json (and therefore frontend/src/types/api.d.ts) is generated
from exactly these definitions. There is no second description of the API.
"""

from datetime import datetime, time
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import (
    AlertKind,
    AlertSeverity,
    AppearanceVerdict,
    CardKind,
    CardStatus,
    ColorName,
    Direction,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    FeeMode,
    LinkConfidence,
    LotFeatureKind,
    NightBasis,
    NodeKind,
    PlateIssue,
    PlateSource,
    PrimarySource,
    SessionStatus,
    SlotState,
    Source,
    UserRole,
    VehicleClass,
    VehicleType,
)
from .mqtt import BoardSlot, HexColor, Ratio, SlotCode

T = TypeVar("T")


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# Generic[T] rather than PEP 695's `class Page[T]`: this class names the paged
# schemas in the OpenAPI document that api.d.ts is generated from, and a lint
# fix must not risk the contract.
class Page(APIModel, Generic[T]):  # noqa: UP046
    """Server-side pagination envelope used by every list endpoint."""

    items: list[T]
    total: int
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=500)


class Message(APIModel):
    detail: str


class HealthOut(APIModel):
    """GET /health - a liveness answer that names what is actually broken."""

    status: str
    version: str
    database: bool
    redis: bool
    mqtt: bool
    uptime_s: float


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
class LoginRequest(APIModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class TokenPair(APIModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshRequest(APIModel):
    refresh_token: str


class UserOut(APIModel):
    id: int
    username: str
    role: UserRole
    is_active: bool
    created_at: datetime


class UserCreate(APIModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=256)
    role: UserRole = UserRole.VIEWER


class UserPatch(APIModel):
    password: str | None = Field(default=None, min_length=8, max_length=256)
    role: UserRole | None = None
    is_active: bool | None = None


# ---------------------------------------------------------------------------
# Public board (no auth, data-minimised - FR-9.7)
# ---------------------------------------------------------------------------
class AvailabilityZone(APIModel):
    """One zone's counts on the public payload. API-only: the MQTT BoardZone
    keeps its original shape (spec 2026-09-15 section 3.4)."""

    id: int
    name: str
    label: str | None = None
    accepts: VehicleClass | None = None
    total: int
    free: int
    occupied: int
    unknown: int


class AvailabilityClass(APIModel):
    """One vehicle class's counts. UNKNOWN is never folded into free."""

    vehicle_class: VehicleClass
    total: int
    free: int
    occupied: int
    unknown: int


class PublicAvailability(APIModel):
    """GET /api/public/availability and WS /ws/public/availability.

    Counts and slot states only. If a field that could identify a vehicle ever
    appears here, test_public_endpoint_is_data_minimised fails.
    """

    total: int
    free: int
    occupied: int
    unknown: int
    zones: list[AvailabilityZone]
    #: Defaults to empty so a snapshot cached before this field existed still
    #: validates; the startup warm-up replaces it within seconds.
    classes: list[AvailabilityClass] = Field(default_factory=list)
    slots: list[BoardSlot]
    updated_at: datetime
    stale: bool = False


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
class DuplicateOut(APIModel):
    """One case of two sessions with one plate, seen from one of them (plan 5a)."""

    case_id: int
    #: The other session of the case; the plate, photos and times below are its own.
    session_id: int
    plate: str | None
    status: SessionStatus
    entry_gate: str | None
    entry_ts: datetime | None
    vehicle_type: VehicleType | None
    color_name: ColorName | None
    recognition_in_id: int | None
    image_in_ref: str | None
    this_checked: bool
    other_checked: bool
    opened_at: datetime
    closed_at: datetime | None
    outcome: DuplicateOutcome | None
    #: Whether this case holds the session it is listed on.
    blocks: bool


class SessionOut(APIModel):
    id: int
    card_uid: str | None
    vehicle_id: int | None
    slot_id: int | None
    slot_code: SlotCode | None = None
    link_confidence: LinkConfidence | None
    plate_in: str | None
    plate_in_conf: Ratio | None
    plate_out: str | None
    plate_out_conf: Ratio | None
    plate_in_original: str | None = Field(
        default=None,
        description="The OCR's own first answer, kept when an operator corrects "
        "the plate so the model's error rate stays measurable (FR-3.9).",
    )
    vehicle_type: VehicleType | None
    color_name: ColorName | None
    color_hex: HexColor | None
    entry_gate: str | None
    exit_gate: str | None
    entry_ts: datetime | None
    exit_ts: datetime | None
    duration_s: int | None
    fee: int | None
    status: SessionStatus
    needs_review: bool
    mismatch_flag: bool
    sim: bool
    image_in_ref: str | None
    image_out_ref: str | None
    plate_crop_in_ref: str | None
    plate_crop_out_ref: str | None
    created_at: datetime
    vehicle_class: VehicleClass | None = None
    #: The session's card's kind, null without a card. Stored when the card is
    #: read at entry (spec 2026-10-01 section 5.1), not looked up now.
    card_kind: CardKind | None = None
    #: A registered tag's plate as it was at entry, in display form: what an exit
    #: with no entry plate is checked against.
    tag_plate: str | None = None
    #: The tag's plate failed plates_match against plate_in. Recomputed when an
    #: operator corrects plate_in; mismatch_flag stays the review flag.
    tag_mismatch: bool = False
    # Plan 4d: gate integration. All defaulted so old callers still validate.
    plate_in_readable: bool | None = None
    plate_in_issues: list[PlateIssue] = []
    plate_in_source: PlateSource | None = None
    plate_out_readable: bool | None = None
    plate_out_issues: list[PlateIssue] = []
    exit_hold_reason: ExitHoldReason | None = None
    exit_capture_missing: bool = False
    #: status == OPEN and exit_hold_reason is not None.
    held: bool = False
    appearance_verdict: AppearanceVerdict | None = None
    appearance_score: float | None = None
    #: A username, or "simulator".
    released_by: str | None = None
    released_at: datetime | None = None
    recognition_in_id: int | None = None
    recognition_out_id: int | None = None
    #: When the exit capture that holds the vehicle arrived; null unless held.
    held_at: datetime | None = None
    # Plan 5a: the gate guard. All defaulted, as above.
    appearance_reasons: list[str] = []
    exit_verdict: ExitVerdict | None = None
    #: A username.
    exit_verdict_by: str | None = None
    exit_verdict_at: datetime | None = None
    vehicle_type_out: VehicleType | None = None
    color_name_out: ColorName | None = None
    duplicates: list[DuplicateOut] = []

    @field_validator(
        "plate_in_issues", "plate_out_issues", "appearance_reasons", "duplicates", mode="before"
    )
    @classmethod
    def _null_is_an_empty_list(cls, value):
        """These columns are NULL until there is something to list."""
        return [] if value is None else value


class SessionPatch(APIModel):
    """Operator corrections. Every field here is audited (FR-8.11)."""

    plate_in: str | None = None
    plate_out: str | None = None
    vehicle_type: VehicleType | None = None
    color_name: ColorName | None = None
    needs_review: bool | None = None
    mismatch_flag: bool | None = None
    force_close: bool | None = Field(
        default=None, description="Close an OPEN session as FORCE_CLOSED."
    )
    note: str | None = None


# ---------------------------------------------------------------------------
# Vehicles
# ---------------------------------------------------------------------------
class VehicleOut(APIModel):
    id: int
    plate_norm: str
    plate_text: str | None
    vehicle_type: VehicleType | None
    color_name: ColorName | None
    color_hex: HexColor | None
    first_seen: datetime
    last_seen: datetime
    visit_count: int
    inconsistent: bool = Field(
        default=False,
        description="Type or colour has differed across visits - a data-quality "
        "signal, not necessarily an error.",
    )
    vehicle_class: VehicleClass | None = None
    #: Owner data is admin-only. tests/test_public_minimisation.py keeps both
    #: names off every public model (FR-9.7).
    owner_name: str | None = None
    owner_ref: str | None = None
    registered_card_uid: str | None = None


# ---------------------------------------------------------------------------
# Zones and slots
# ---------------------------------------------------------------------------
class ZoneOut(APIModel):
    id: int
    name: str
    camera_url: str | None
    node_id: str | None
    calibration_frame_ref: str | None
    #: Every slot in the zone has this class (spec 2026-10-01 section 6).
    accepts: VehicleClass
    slot_count: int = 0
    created_at: datetime


class ZoneCreate(APIModel):
    name: str = Field(min_length=1, max_length=64)
    camera_url: str | None = None
    node_id: str | None = None
    #: Required: a zone's class is never guessed (spec 2026-10-01 section 6).
    accepts: VehicleClass


class ZonePatch(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    camera_url: str | None = None
    node_id: str | None = None
    calibration_frame_ref: str | None = None
    accepts: VehicleClass | None = Field(
        default=None,
        description="Refused with 409 while the zone has active slots; re-classes its "
        "inactive ones (spec 2026-10-01 section 6).",
    )

    @field_validator("accepts")
    @classmethod
    def _a_class_is_never_null(cls, value: VehicleClass | None) -> VehicleClass:
        """Leave the field out to keep the class: zones.accepts is not null."""
        if value is None:
            raise ValueError("accepts cannot be null; leave it out to keep the zone's class")
        return value


class SlotOut(APIModel):
    id: int
    zone_id: int
    code: SlotCode
    polygon: list[tuple[float, float]] | None
    #: Lot-plan metres (spec 2026-09-15); separate from `polygon`, which is
    #: normalised camera-image space.
    map_polygon: list[tuple[float, float]] | None = None
    accepts: VehicleClass = VehicleClass.CAR
    sonar_node_id: str | None
    sonar_index: int | None
    primary_source: PrimarySource
    is_active: bool
    created_at: datetime
    # Current state, joined from slot_state. Derived - never the source of truth.
    state: SlotState = SlotState.UNKNOWN
    fill_ratio: Ratio | None = None
    distance_mm: int | None = None
    source: Source | None = None
    confidence: Ratio | None = None
    updated_at: datetime | None = None
    # Per-source current state, so the dashboard's "Both" mode can outline a
    # disagreement without a second round trip.
    camera_state: SlotState | None = None
    ultrasonic_state: SlotState | None = None
    disagree: bool = False


#: A lot-plan coordinate in metres: finite, never NaN or infinity.
PlanCoordinate = Annotated[float, Field(allow_inf_nan=False)]
#: A bay on the lot plan: exactly four [x, z] corners in metres, the shape every
#: seeded bay has (spec 2026-10-01 section 7).
PlanQuad = Annotated[
    list[tuple[PlanCoordinate, PlanCoordinate]], Field(min_length=4, max_length=4)
]


class SlotCreate(APIModel):
    zone_id: int
    code: SlotCode
    polygon: list[tuple[float, float]] | None = Field(default=None, min_length=3)
    sonar_node_id: str | None = None
    sonar_index: int | None = Field(default=None, ge=0)
    primary_source: PrimarySource = PrimarySource.ULTRASONIC
    is_active: bool = True
    #: Where the bay is drawn on the lot plan. The route refuses a corner outside
    #: the lot's features.
    map_polygon: PlanQuad | None = None


class SlotPatch(APIModel):
    code: SlotCode | None = None
    polygon: list[tuple[float, float]] | None = Field(default=None, min_length=3)
    sonar_node_id: str | None = None
    sonar_index: int | None = Field(default=None, ge=0)
    primary_source: PrimarySource | None = None
    is_active: bool | None = None
    #: An explicit null takes the slot off the lot plan.
    map_polygon: PlanQuad | None = None


# ---------------------------------------------------------------------------
# Lot plan - spec 2026-09-15 section 3.5. Geometry in lot-plan metres:
# +x east, +z north.
# ---------------------------------------------------------------------------
PlanPoint = tuple[float, float]
PlanBounds = tuple[float, float, float, float]


class LotFeature(APIModel):
    """A plaza, road or aisle as a closed polygon, or a lane as an open path in
    driving order (spec 2026-09-19 section 2.2)."""

    kind: LotFeatureKind
    label: str | None = None
    polygon: list[PlanPoint]


class LotPlanZone(APIModel):
    id: int
    label: str | None = None
    accepts: VehicleClass | None = None


class LotPlanSlot(APIModel):
    code: SlotCode
    zone_id: int
    accepts: VehicleClass
    map_polygon: list[PlanPoint] | None = None


class LotPlanGate(APIModel):
    label: str
    direction: Direction | None = None
    accepts: VehicleClass | None = None
    map_xy: PlanPoint


class LotPlan(APIModel):
    """GET /api/public/lot-plan: static geometry for the board.

    No slot state (the board joins that from the public WebSocket by code), no
    node id, nothing that could identify a vehicle (FR-9.7).
    """

    bounds: PlanBounds
    zones: list[LotPlanZone]
    slots: list[LotPlanSlot]
    gates: list[LotPlanGate]
    features: list[LotFeature]


class LotMapZone(LotPlanZone):
    name: str
    node_id: str | None = None


class LotMapGate(LotPlanGate):
    node_id: str
    online: bool = False


class LotMap(APIModel):
    """GET /api/v1/lot-map: the admin plan, with per-source slot state."""

    bounds: PlanBounds
    zones: list[LotMapZone]
    slots: list[SlotOut]
    gates: list[LotMapGate]
    features: list[LotFeature]


class SlotHistoryPoint(APIModel):
    ts: datetime
    state: SlotState
    fill_ratio: Ratio | None
    distance_mm: int | None
    source: Source
    confidence: Ratio | None
    node_id: str | None
    sim: bool


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------
class CardVehicle(APIModel):
    """The vehicle a registered tag is bound to."""

    id: int
    plate_text: str | None = None
    vehicle_class: VehicleClass | None = None
    owner_name: str | None = None
    owner_ref: str | None = None


class CardOut(APIModel):
    uid: str
    label: str | None
    status: CardStatus
    kind: CardKind = CardKind.GUEST
    issued_at: datetime
    blocked_reason: str | None
    open_session_id: int | None = None
    vehicle: CardVehicle | None = None


class CardRegistration(APIModel):
    """Bind a tag to a vehicle. The vehicle is found by its normalised plate, or
    created (spec 2026-09-17 section 4.2)."""

    plate: str = Field(min_length=1, max_length=24)
    vehicle_class: VehicleClass
    owner_name: str | None = Field(default=None, max_length=128)
    owner_ref: str | None = Field(
        default=None, max_length=64, description="For example a student ID."
    )


class CardCreate(APIModel):
    uid: str = Field(min_length=1, max_length=32)
    label: str | None = Field(default=None, max_length=64)
    registration: CardRegistration | None = Field(
        default=None, description="Issue a registered tag instead of a guest card."
    )


class CardPatch(APIModel):
    label: str | None = Field(default=None, max_length=64)
    status: CardStatus | None = None
    blocked_reason: str | None = Field(default=None, max_length=256)


# ---------------------------------------------------------------------------
# Gates and nodes
# ---------------------------------------------------------------------------
class GateActionRequest(APIModel):
    reason: str = Field(
        min_length=1, max_length=256, description="Required: it lands in the audit log."
    )
    auto_close_s: int | None = Field(default=15, ge=0, le=300)


class GateActionResult(APIModel):
    gate_id: str
    action: str
    published: bool
    ts: datetime


class NodeOut(APIModel):
    id: str
    kind: NodeKind
    label: str | None
    fw_version: str | None
    ip: str | None
    last_seen: datetime | None
    online: bool
    age_s: float | None = None
    cpu_pct: float | None = None
    mem_pct: float | None = None
    temp_c: float | None = None
    rssi: int | None = None
    created_at: datetime
    #: Set when an admin retired the node (spec 2026-10-01 section 2.1).
    retired_at: datetime | None = None


class NodeCreate(APIModel):
    id: str = Field(min_length=1, max_length=64)
    kind: NodeKind
    label: str | None = Field(default=None, max_length=64)


class NodeHealthPoint(APIModel):
    ts: datetime
    online: bool
    cpu_pct: float | None
    mem_pct: float | None
    temp_c: float | None
    rssi: int | None


# ---------------------------------------------------------------------------
# Statistics (FR-8.7)
# ---------------------------------------------------------------------------
class OccupancyPoint(APIModel):
    bucket: datetime
    zone_id: int | None
    avg_occupied: float
    avg_total: float
    occupancy_pct: float


class TrafficPoint(APIModel):
    bucket: datetime
    entries: int
    exits: int


class DwellStats(APIModel):
    count: int
    median_s: float | None
    p95_s: float | None
    mean_s: float | None
    histogram: list["DwellBucket"]


class DwellBucket(APIModel):
    lower_s: int
    upper_s: int
    count: int


class DistributionItem(APIModel):
    key: str
    label: str
    count: int
    hex: HexColor | None = None


class SlotTurnover(APIModel):
    slot_id: int
    code: SlotCode
    occupations: int
    total_occupied_s: int


class HeatmapCell(APIModel):
    dow: int = Field(ge=0, le=6, description="0 = Monday")
    hour: int = Field(ge=0, le=23)
    occupancy_pct: float
    samples: int


# ---------------------------------------------------------------------------
# Evaluation (FR-10)
# ---------------------------------------------------------------------------
class ConfusionMatrix(APIModel):
    """Binary confusion against ground truth, with occupied as the positive class."""

    source: Source
    true_positive: int
    false_positive: int
    true_negative: int
    false_negative: int


class SourceMetrics(APIModel):
    source: Source
    n: int
    accuracy: float | None
    precision: float | None
    recall: float | None
    f1: float | None
    confusion: ConfusionMatrix
    period: str = Field(default="all", description="all | day | night")


class LatencyStats(APIModel):
    source: Source
    n: int
    median_ms: float | None
    p95_ms: float | None
    min_ms: float | None
    max_ms: float | None


class EvaluationMetrics(APIModel):
    from_ts: datetime
    to_ts: datetime
    metrics: list[SourceMetrics]
    latency: list[LatencyStats]


class Disagreement(APIModel):
    ts: datetime
    slot_id: int
    slot_code: SlotCode
    camera_state: SlotState
    ultrasonic_state: SlotState
    camera_fill_ratio: Ratio | None
    ultrasonic_distance_mm: int | None
    ground_truth: SlotState | None


class GroundTruthIn(APIModel):
    """POST /api/v1/evaluation/ground_truth - an operator asserting reality.

    The same body goes to POST /api/internal/sim/ground_truth, where the
    simulator's token marks the row simulated. There is no sim field: the route
    decides, so an operator's annotation is never marked simulated.
    """

    slot_code: SlotCode
    state: SlotState
    ts: datetime | None = Field(
        default=None, description="Defaults to now. Set it to backfill from video."
    )
    note: str | None = Field(default=None, max_length=256)


class ThresholdSweepPoint(APIModel):
    """Accuracy as a function of T_occupied, recomputed from stored fill_ratio -
    no re-inference required, because the ratio was stored on every event.
    """

    threshold: Ratio
    accuracy: float
    precision: float | None
    recall: float | None
    f1: float | None
    n: int


# ---------------------------------------------------------------------------
# The KPI row (spec 2026-09-17 section 4.6)
# ---------------------------------------------------------------------------
class RevenueToday(APIModel):
    """Fees of sessions that closed today, lot time, per class."""

    motorbike: int = 0
    car: int = 0


class StatsSummary(APIModel):
    """GET /api/v1/stats/summary."""

    vehicles_inside: int
    needs_review: int
    entries_today: int
    revenue_today: RevenueToday


# ---------------------------------------------------------------------------
# Fee policy (OD-4)
# ---------------------------------------------------------------------------
class FeePolicyOut(APIModel):
    id: int
    name: str
    #: Wall-clock tariff (spec 2026-09-09 section 5). Optional with defaults: a
    #: row from before the fields existed must still validate.
    vehicle_class: VehicleClass | None = None
    mode: FeeMode = FeeMode.BLOCK
    flat_fee: int = 0
    night_flat_fee: int | None = None
    night_from: time | None = None
    night_basis: NightBasis = NightBasis.OVERLAP
    curfew_at: time | None = None
    overtime_block_minutes: int = 60
    overtime_block_fee: int = 0
    overnight_fee: int | None = None
    free_minutes: int
    first_block_minutes: int
    first_block_fee: int
    additional_block_minutes: int
    additional_block_fee: int
    daily_cap: int | None
    currency: str
    is_active: bool


class FeePolicyIn(APIModel):
    """Create a fee policy (spec 2026-09-17 section 4.5); also the whole a PATCH
    must make.

    A PATCH body is a FeePolicyPatch: the route merges the fields it sends onto
    the saved policy and validates the result as this model. An error the
    validator below raises is model-level: its loc is ["body"], and its message
    starts with the field it is about, which is how the settings page places it
    (spec 2026-09-26 section 5.3).
    """

    name: str = Field(min_length=1, max_length=64)
    vehicle_class: VehicleClass | None = Field(
        default=None, description="Null is the class-less default policy."
    )
    mode: FeeMode = FeeMode.BLOCK
    # FLAT: the wall-clock tariff (spec 2026-09-09 section 5).
    flat_fee: int | None = Field(default=None, ge=0)
    night_flat_fee: int | None = Field(default=None, ge=0)
    night_from: time | None = None
    night_basis: NightBasis = NightBasis.OVERLAP
    curfew_at: time | None = None
    overtime_block_minutes: int = Field(default=60, ge=1, le=1440)
    overtime_block_fee: int = Field(default=0, ge=0)
    overnight_fee: int | None = Field(default=None, ge=0)
    # BLOCK: the duration tariff. The defaults are the table's.
    free_minutes: int = Field(default=15, ge=0, le=1440)
    first_block_minutes: int = Field(default=60, ge=1, le=1440)
    first_block_fee: int = Field(default=10_000, ge=0)
    additional_block_minutes: int = Field(default=60, ge=1, le=1440)
    additional_block_fee: int = Field(default=10_000, ge=0)
    daily_cap: int | None = Field(default=None, ge=0)
    currency: str = Field(default="VND", min_length=3, max_length=3)
    is_active: bool = True

    @model_validator(mode="after")
    def _complete_for_its_mode(self) -> "FeePolicyIn":
        """A flat policy must say what it charges. Every message starts with the
        field it is about: the settings page shows it under that field."""
        if self.mode is FeeMode.FLAT:
            if self.flat_fee is None:
                raise ValueError("flat_fee: required for a flat policy")
            if self.night_flat_fee is not None and self.night_from is None:
                raise ValueError("night_from: required when a night fee is set")
            if self.overtime_block_fee > 0 and self.curfew_at is None:
                raise ValueError("curfew_at: required when an overtime fee is set")
            if self.curfew_at is not None and self.overnight_fee is None:
                raise ValueError(
                    "overnight_fee: required with a curfew, so a stay past midnight is priced"
                )
        return self


class FeePolicyPatch(APIModel):
    """PATCH /api/v1/settings/fee_policy/{id} (spec 2026-09-26 section 3.3).

    Every FeePolicyIn field, each optional and with the same limits, and no
    model validator: the route merges the fields a request sends onto the saved
    policy and validates the result as a whole FeePolicyIn (spec 2026-09-17
    section 4.5), so a partial body is judged by the policy it makes. A field
    sent as null clears a nullable field; for one that cannot be null, the
    merged validation answers 422 at ["body", "<field>"]. An error the merged
    policy's validator raises is model-level: its loc is ["body"], and its
    message starts with the field it is about (spec 2026-09-26 section 5.3).
    """

    name: str | None = Field(default=None, min_length=1, max_length=64)
    vehicle_class: VehicleClass | None = None
    mode: FeeMode | None = None
    flat_fee: int | None = Field(default=None, ge=0)
    night_flat_fee: int | None = Field(default=None, ge=0)
    night_from: time | None = None
    night_basis: NightBasis | None = None
    curfew_at: time | None = None
    overtime_block_minutes: int | None = Field(default=None, ge=1, le=1440)
    overtime_block_fee: int | None = Field(default=None, ge=0)
    overnight_fee: int | None = Field(default=None, ge=0)
    free_minutes: int | None = Field(default=None, ge=0, le=1440)
    first_block_minutes: int | None = Field(default=None, ge=1, le=1440)
    first_block_fee: int | None = Field(default=None, ge=0)
    additional_block_minutes: int | None = Field(default=None, ge=1, le=1440)
    additional_block_fee: int | None = Field(default=None, ge=0)
    daily_cap: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_active: bool | None = None


class FeeQuote(APIModel):
    duration_s: int
    fee: int
    currency: str
    #: Null for a draft quote: that policy is not saved.
    policy_id: int | None = None
    breakdown: str


class FeeQuoteDraft(APIModel):
    """POST /api/v1/settings/fee_quote: what an unsaved policy would charge."""

    policy: FeePolicyIn
    entry_ts: datetime = Field(description="Stay start, ISO 8601 with timezone")
    exit_ts: datetime = Field(description="Stay end, ISO 8601 with timezone")


# ---------------------------------------------------------------------------
# Alerts and audit
# ---------------------------------------------------------------------------
class AlertOut(APIModel):
    id: int
    ts: datetime
    severity: AlertSeverity
    kind: AlertKind
    entity: str | None
    entity_id: str | None
    message: str
    acknowledged_by: int | None
    acknowledged_at: datetime | None


class AuditOut(APIModel):
    id: int
    ts: datetime
    user_id: int | None
    #: Joined from users, so it is absent on the AuditLog row this is validated
    #: from and filled in by the handler. Needs an explicit default: in Pydantic
    #: `str | None` without one is a REQUIRED field that happens to accept null,
    #: which made every audit page a 500.
    username: str | None = None
    action: str
    entity: str | None
    entity_id: str | None
    detail: dict | None
    ip: str | None


# ---------------------------------------------------------------------------
# Settings pushed to nodes (doc 06 section 7.9)
# ---------------------------------------------------------------------------
class ThresholdSettings(APIModel):
    t_occupied: Ratio = 0.45
    t_free: Ratio = 0.25
    tick_interval_s: float = Field(default=2.0, gt=0, le=60)
    n_of_m_n: int = Field(default=2, ge=1, le=10)
    n_of_m_m: int = Field(default=3, ge=1, le=10)
    offline_after_s: int = Field(default=30, ge=5, le=600)
    stale_after_s: int = Field(default=30, ge=5, le=600)


class RetentionSettings(APIModel):
    sensor_readings_days: int = Field(default=30, ge=1)
    node_health_days: int = Field(default=30, ge=1)
    slot_events_days: int = Field(default=365, ge=1)
    detections_days: int = Field(default=365, ge=1)
    media_days: int = Field(default=30, ge=1, description="NFR-9: plate image retention.")


DwellStats.model_rebuild()
