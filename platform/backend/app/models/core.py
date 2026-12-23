"""Relational tables - doc 06 section 4.1."""

from datetime import datetime, time

import sqlalchemy as sa
from sp_schemas.enums import (
    AlertKind,
    AlertSeverity,
    AppearanceVerdict,
    BarrierState,
    CardKind,
    CardStatus,
    ColorName,
    ExitHoldReason,
    ExitVerdict,
    FeeMode,
    LinkConfidence,
    LotFeatureKind,
    NightBasis,
    NodeKind,
    PlateSource,
    PrimarySource,
    SessionStatus,
    SlotState,
    Source,
    UserRole,
    VehicleClass,
    VehicleType,
)
from sqlmodel import Field, SQLModel

from .base import JSONB, TZDateTime, enum_column, utcnow


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(sa_column=sa.Column(sa.String(64), unique=True, nullable=False))
    password_hash: str = Field(sa_column=sa.Column(sa.String(255), nullable=False))
    role: UserRole = Field(
        default=UserRole.VIEWER,
        sa_column=sa.Column(
            enum_column(UserRole), nullable=False, server_default=UserRole.VIEWER.value
        ),
    )
    is_active: bool = Field(
        default=True, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.true())
    )
    created_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )


class Node(SQLModel, table=True):
    """A physical device. The id is the MQTT client id and the topic segment."""

    __tablename__ = "nodes"

    id: str = Field(sa_column=sa.Column(sa.String(64), primary_key=True))
    kind: NodeKind = Field(sa_column=sa.Column(enum_column(NodeKind), nullable=False))
    label: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    fw_version: str | None = Field(default=None, sa_column=sa.Column(sa.String(32)))
    ip: str | None = Field(default=None, sa_column=sa.Column(sa.String(45)))
    last_seen: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime, index=True))
    online: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )
    #: Set when an admin retires the node (spec 2026-10-01 section 2). A
    #: retired node keeps its row and its history, and leaves the device list,
    #: the offline counts and the offline sweep.
    retired_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
    config: dict | None = Field(default=None, sa_column=sa.Column(JSONB))
    created_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )


class Zone(SQLModel, table=True):
    __tablename__ = "zones"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(sa_column=sa.Column(sa.String(64), nullable=False))
    camera_url: str | None = Field(default=None, sa_column=sa.Column(sa.String(512)))
    calibration_frame_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(512)))
    node_id: str | None = Field(
        default=None,
        sa_column=sa.Column(sa.String(64), sa.ForeignKey("nodes.id", ondelete="SET NULL")),
    )
    accepts: VehicleClass = Field(
        default=VehicleClass.CAR,
        sa_column=sa.Column(enum_column(VehicleClass), nullable=False,
                            server_default=VehicleClass.CAR.value),
    )
    map_label: str | None = Field(default=None, sa_column=sa.Column(sa.String(32)))
    created_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )


class Slot(SQLModel, table=True):
    """A parking slot.

    Adding slot 11 is a row here plus a polygon - never a code change (NFR-10).
    """

    __tablename__ = "slots"

    id: int | None = Field(default=None, primary_key=True)
    zone_id: int = Field(
        sa_column=sa.Column(
            sa.Integer,
            sa.ForeignKey("zones.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    code: str = Field(sa_column=sa.Column(sa.String(16), unique=True, nullable=False))
    #: [[x, y], ...] in NORMALISED image coords (0..1), so a camera swap or a
    #: resolution change does not invalidate every calibration.
    polygon: list | None = Field(default=None, sa_column=sa.Column(JSONB))
    accepts: VehicleClass = Field(
        default=VehicleClass.CAR,
        sa_column=sa.Column(enum_column(VehicleClass), nullable=False,
                            server_default=VehicleClass.CAR.value, index=True),
    )
    #: Four [x, z] points in METRES on the lot plan. Deliberately separate from
    #: `polygon`, which is normalised 0-1 CAMERA-IMAGE space: with seven cameras
    #: every zone occupies the same 0-1 square, so a lot map drawn from `polygon`
    #: would stack them on top of each other.
    map_polygon: list | None = Field(default=None, sa_column=sa.Column(JSONB))
    sonar_node_id: str | None = Field(
        default=None,
        sa_column=sa.Column(sa.String(64), sa.ForeignKey("nodes.id", ondelete="SET NULL")),
    )
    sonar_index: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    primary_source: PrimarySource = Field(
        default=PrimarySource.CAMERA,
        sa_column=sa.Column(
            enum_column(PrimarySource), nullable=False, server_default=PrimarySource.CAMERA.value
        ),
    )
    is_active: bool = Field(
        default=True, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.true())
    )
    created_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )


class LotFeature(SQLModel, table=True):
    """A non-parking area of the lot plan: a plaza, a road or an aisle.

    Written by scripts/seed.py from scripts/lot_geometry.py, read by the
    lot-map endpoints (spec 2026-09-15 section 3.2). Static: the seed rewrites
    every row on each run.
    """

    __tablename__ = "lot_features"

    id: int | None = Field(default=None, primary_key=True)
    kind: LotFeatureKind = Field(sa_column=sa.Column(enum_column(LotFeatureKind), nullable=False))
    label: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    #: [[x, z], ...] in METRES on the lot plan, like Slot.map_polygon.
    polygon: list = Field(sa_column=sa.Column(JSONB, nullable=False))


class SlotStateRow(SQLModel, table=True):
    """Current state only, one row per slot. Derived, never the source of truth.

    AD-3: this is the *only* place the two sources collapse into one value, and
    it collapses them according to slots.primary_source. slot_events keeps both.
    """

    __tablename__ = "slot_state"

    slot_id: int = Field(
        sa_column=sa.Column(
            sa.Integer, sa.ForeignKey("slots.id", ondelete="CASCADE"), primary_key=True
        )
    )
    state: SlotState = Field(
        default=SlotState.UNKNOWN,
        sa_column=sa.Column(
            enum_column(SlotState), nullable=False, server_default=SlotState.UNKNOWN.value
        ),
    )
    fill_ratio: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    distance_mm: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    source: Source | None = Field(default=None, sa_column=sa.Column(enum_column(Source)))
    confidence: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    updated_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )
    #: Latest per-source state, kept side by side so the dashboard's "Both" mode
    #: and the disagreement query need no window function over the hypertable.
    camera_state: SlotState | None = Field(
        default=None, sa_column=sa.Column(enum_column(SlotState))
    )
    camera_updated_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
    camera_fill_ratio: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    ultrasonic_state: SlotState | None = Field(
        default=None, sa_column=sa.Column(enum_column(SlotState))
    )
    ultrasonic_updated_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
    ultrasonic_distance_mm: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))


class Card(SQLModel, table=True):
    __tablename__ = "cards"

    uid: str = Field(sa_column=sa.Column(sa.String(32), primary_key=True))
    label: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    status: CardStatus = Field(
        default=CardStatus.AVAILABLE,
        sa_column=sa.Column(
            enum_column(CardStatus), nullable=False, server_default=CardStatus.AVAILABLE.value
        ),
    )
    kind: CardKind = Field(
        default=CardKind.GUEST,
        sa_column=sa.Column(enum_column(CardKind), nullable=False,
                            server_default=CardKind.GUEST.value),
    )
    vehicle_id: int | None = Field(
        default=None,
        sa_column=sa.Column(
            sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="SET NULL", name="fk_cards_vehicle_id"),
            index=True,
        ),
    )
    issued_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )
    blocked_reason: str | None = Field(default=None, sa_column=sa.Column(sa.String(256)))


class Vehicle(SQLModel, table=True):
    __tablename__ = "vehicles"

    id: int | None = Field(default=None, primary_key=True)
    plate_norm: str = Field(sa_column=sa.Column(sa.String(16), unique=True, nullable=False))
    plate_text: str | None = Field(default=None, sa_column=sa.Column(sa.String(24)))
    vehicle_type: VehicleType | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleType))
    )
    vehicle_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass), index=True))
    color_name: ColorName | None = Field(default=None, sa_column=sa.Column(enum_column(ColorName)))
    color_hex: str | None = Field(default=None, sa_column=sa.Column(sa.String(7)))
    owner_name: str | None = Field(default=None, sa_column=sa.Column(sa.String(128)))
    owner_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(64), index=True))
    first_seen: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )
    last_seen: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False, index=True)
    )
    visit_count: int = Field(
        default=0, sa_column=sa.Column(sa.Integer, nullable=False, server_default="0")
    )
    #: Type or colour has differed between visits. A data-quality signal for the
    #: report, not by itself an error.
    inconsistent: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )


class ParkingSession(SQLModel, table=True):
    """Doc 01 section 5.1: NONE -> PENDING -> OPEN -> CLOSED."""

    __tablename__ = "sessions"
    __table_args__ = (sa.Index("ix_sessions_held", "status", "exit_hold_reason"),)

    id: int | None = Field(default=None, primary_key=True)
    card_uid: str | None = Field(
        default=None,
        sa_column=sa.Column(
            sa.String(32), sa.ForeignKey("cards.uid", ondelete="SET NULL"), index=True
        ),
    )
    vehicle_id: int | None = Field(
        default=None,
        sa_column=sa.Column(
            sa.Integer, sa.ForeignKey("vehicles.id", ondelete="SET NULL"), index=True
        ),
    )
    slot_id: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("slots.id", ondelete="SET NULL")),
    )
    link_confidence: LinkConfidence | None = Field(
        default=None, sa_column=sa.Column(enum_column(LinkConfidence))
    )

    plate_in: str | None = Field(default=None, sa_column=sa.Column(sa.String(16), index=True))
    plate_in_conf: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    plate_out: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))
    plate_out_conf: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    #: The OCR's own first answer, preserved when an operator corrects the plate
    #: so "how often was the model wrong" stays a query (FR-3.9, doc 06 s7.3).
    plate_in_original: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))

    vehicle_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass), index=True))
    vehicle_type: VehicleType | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleType))
    )
    color_name: ColorName | None = Field(default=None, sa_column=sa.Column(enum_column(ColorName)))
    color_hex: str | None = Field(default=None, sa_column=sa.Column(sa.String(7)))

    entry_gate: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    exit_gate: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    entry_ts: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime, index=True))
    #: Indexed: the revenue and time-bucket stats range on it (spec 2026-10-01
    #: section 9.1).
    exit_ts: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime, index=True))
    duration_s: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    fee: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))

    status: SessionStatus = Field(
        default=SessionStatus.PENDING,
        sa_column=sa.Column(
            enum_column(SessionStatus),
            nullable=False,
            index=True,
            server_default=SessionStatus.PENDING.value,
        ),
    )
    needs_review: bool = Field(
        default=False,
        sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false(), index=True),
    )
    mismatch_flag: bool = Field(
        default=False,
        sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false(), index=True),
    )
    #: What the session remembers about its card, written when the card is
    #: read at entry (spec 2026-10-01 section 5.1): the card's kind, a
    #: registered tag's plate (normalised, like plate_in), and whether that
    #: plate failed plates_match against plate_in. mismatch_flag stays the
    #: review flag; tag_mismatch is the fact.
    card_kind: CardKind | None = Field(
        default=None, sa_column=sa.Column(enum_column(CardKind))
    )
    tag_plate: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))
    tag_mismatch: bool = Field(
        default=False,
        sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false()),
    )
    #: Plan 4d gate integration. Readability of each side's plate and why it
    #: could not be read (PlateIssue values), and where the entry plate came
    #: from. NULL means not decided (no capture, or a session from before 4d).
    plate_in_readable: bool | None = Field(default=None, sa_column=sa.Column(sa.Boolean))
    plate_in_issues: list | None = Field(default=None, sa_column=sa.Column(JSONB))
    plate_in_source: PlateSource | None = Field(
        default=None, sa_column=sa.Column(enum_column(PlateSource))
    )
    plate_out_readable: bool | None = Field(default=None, sa_column=sa.Column(sa.Boolean))
    plate_out_issues: list | None = Field(default=None, sa_column=sa.Column(JSONB))
    #: Held means status OPEN and this is set; only a release or a force-close
    #: clears it.
    exit_hold_reason: ExitHoldReason | None = Field(
        default=None, sa_column=sa.Column(enum_column(ExitHoldReason))
    )
    #: No capture at all at the exit: the session is flagged, and the barrier
    #: opened (FR-1.5) unless the plate is already inside.
    exit_capture_missing: bool = Field(
        default=False,
        sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false()),
    )
    appearance_verdict: AppearanceVerdict | None = Field(
        default=None, sa_column=sa.Column(enum_column(AppearanceVerdict))
    )
    appearance_score: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    #: Plan 5a: why the verdict is what it is.
    appearance_reasons: list | None = Field(default=None, sa_column=sa.Column(JSONB))
    #: Who released a held barrier: a user, or a simulator (released_by NULL).
    released_by: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    released_by_sim: bool = Field(
        default=False,
        sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false()),
    )
    released_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
    #: Plan 5a: the guard's answer about the vehicle at the exit, who gave it and when.
    exit_verdict: ExitVerdict | None = Field(
        default=None, sa_column=sa.Column(enum_column(ExitVerdict))
    )
    exit_verdict_by: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    exit_verdict_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
    #: Doc 06 section 7.2 shows sim as a session flag; FR-10 excludes simulated
    #: rows from every evaluation query.
    sim: bool = Field(
        default=False,
        sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false(), index=True),
    )

    image_in_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(512)))
    image_out_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(512)))
    plate_crop_in_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(512)))
    plate_crop_out_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(512)))
    created_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False, index=True)
    )


class FeePolicy(SQLModel, table=True):
    """OD-4. Block-based, which expresses a flat hourly rate as a special case:
    first_block = additional_block = 60 minutes with the same fee.
    """

    __tablename__ = "fee_policy"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(sa_column=sa.Column(sa.String(64), nullable=False))
    vehicle_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass), index=True)
    )
    mode: FeeMode = Field(
        default=FeeMode.BLOCK,
        sa_column=sa.Column(
            enum_column(FeeMode), nullable=False, server_default=FeeMode.BLOCK.value
        ),
    )
    flat_fee: int = Field(
        default=0, sa_column=sa.Column(sa.Integer, nullable=False, server_default="0")
    )
    night_flat_fee: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    night_from: time | None = Field(default=None, sa_column=sa.Column(sa.Time))
    night_basis: NightBasis = Field(
        default=NightBasis.OVERLAP,
        sa_column=sa.Column(
            enum_column(NightBasis), nullable=False, server_default=NightBasis.OVERLAP.value
        ),
    )
    curfew_at: time | None = Field(default=None, sa_column=sa.Column(sa.Time))
    overtime_block_minutes: int = Field(
        default=60, sa_column=sa.Column(sa.Integer, nullable=False, server_default="60")
    )
    overtime_block_fee: int = Field(
        default=0, sa_column=sa.Column(sa.Integer, nullable=False, server_default="0")
    )
    overnight_fee: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    free_minutes: int = Field(
        default=15, sa_column=sa.Column(sa.Integer, nullable=False, server_default="15")
    )
    first_block_minutes: int = Field(
        default=60, sa_column=sa.Column(sa.Integer, nullable=False, server_default="60")
    )
    first_block_fee: int = Field(
        default=10000, sa_column=sa.Column(sa.Integer, nullable=False, server_default="10000")
    )
    additional_block_minutes: int = Field(
        default=60, sa_column=sa.Column(sa.Integer, nullable=False, server_default="60")
    )
    additional_block_fee: int = Field(
        default=10000, sa_column=sa.Column(sa.Integer, nullable=False, server_default="10000")
    )
    daily_cap: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    currency: str = Field(
        default="VND", sa_column=sa.Column(sa.String(3), nullable=False, server_default="VND")
    )
    is_active: bool = Field(
        default=True, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.true())
    )


class AuditLog(SQLModel, table=True):
    """FR-8.11. Append-only: nothing in the API updates or deletes a row here."""

    __tablename__ = "audit_log"

    id: int | None = Field(default=None, primary_key=True)
    ts: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False, index=True)
    )
    user_id: int | None = Field(
        default=None,
        sa_column=sa.Column(
            sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
        ),
    )
    action: str = Field(sa_column=sa.Column(sa.String(64), nullable=False, index=True))
    entity: str | None = Field(default=None, sa_column=sa.Column(sa.String(32)))
    entity_id: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    detail: dict | None = Field(default=None, sa_column=sa.Column(JSONB))
    ip: str | None = Field(default=None, sa_column=sa.Column(sa.String(45)))


class Alert(SQLModel, table=True):
    __tablename__ = "alerts"

    id: int | None = Field(default=None, primary_key=True)
    ts: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False, index=True)
    )
    severity: AlertSeverity = Field(sa_column=sa.Column(enum_column(AlertSeverity), nullable=False))
    kind: AlertKind = Field(sa_column=sa.Column(enum_column(AlertKind), nullable=False, index=True))
    entity: str | None = Field(default=None, sa_column=sa.Column(sa.String(32)))
    entity_id: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    message: str = Field(sa_column=sa.Column(sa.String(512), nullable=False))
    acknowledged_by: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    acknowledged_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))


class GateStatusRow(SQLModel, table=True):
    """Latest retained barrier status per gate, so the dashboard's gate strip
    does not have to subscribe to MQTT itself."""

    __tablename__ = "gate_status"

    gate_id: str = Field(sa_column=sa.Column(sa.String(64), primary_key=True))
    barrier: BarrierState | None = Field(
        default=None, sa_column=sa.Column(enum_column(BarrierState))
    )
    online: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )
    last_action: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))
    last_reason: str | None = Field(default=None, sa_column=sa.Column(sa.String(256)))
    updated_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )
