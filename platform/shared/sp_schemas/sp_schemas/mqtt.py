"""Every MQTT payload in the system - doc 06 section 5.

A payload shape is defined exactly once, here. The backend imports these for
parsing; edge nodes import them for publishing, so a node physically cannot
put a malformed payload on the wire.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import (
    VEHICLE_TYPE_CLASS,
    BarrierState,
    ColorName,
    Direction,
    GateAction,
    PlateBgClass,
    PlateIssue,
    PlateLineType,
    PrimarySource,
    SlotState,
    Source,
    VehicleClass,
    VehicleType,
)

Ratio = Annotated[float, Field(ge=0.0, le=1.0)]
HexColor = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
SlotCode = Annotated[str, Field(min_length=1, max_length=16)]


class SPModel(BaseModel):
    """Base for every wire model. Unknown fields are an error, not a shrug."""

    model_config = ConfigDict(extra="forbid")


class Envelope(SPModel):
    """Doc 06 section 3. Carried by every edge-to-server payload."""

    event_id: UUID = Field(description="UUIDv7, client-generated. The idempotency key.")
    schema_version: int = 1
    node_id: str = Field(min_length=1, max_length=64)
    ts: datetime = Field(description="UTC, node clock, ISO 8601.")
    sim: bool = Field(default=False, description="True for anything from the Unity simulator.")


# ---------------------------------------------------------------------------
# spl/v1/gate/{gate_id}/event        edge -> srv   QoS1
# ---------------------------------------------------------------------------
class GateEvent(Envelope):
    """An entry or exit detection: plate, type and colour from one capture burst.

    plate_text and plate_norm are optional on purpose: FR-1.5 requires that a
    failed inference still admits the vehicle, with needs_review = True.
    """

    direction: Direction
    plate_text: str | None = Field(default=None, description="Display form, e.g. 51K-123.45")
    plate_norm: str | None = Field(default=None, description="Uppercase, separators stripped")
    plate_conf: Ratio | None = None
    plate_line_type: PlateLineType | None = None
    plate_bg_class: PlateBgClass | None = None
    vehicle_type: VehicleType | None = None
    vehicle_class: VehicleClass | None = Field(
        default=None,
        description="Coarse class. The gate lane determines it, so it survives an ANPR failure.",
    )
    type_conf: Ratio | None = None
    color_name: ColorName | None = None
    color_hex: HexColor | None = None
    color_conf: Ratio | None = None
    image_ref: str | None = None
    plate_crop_ref: str | None = None
    needs_review: bool = False
    plate_issues: list[PlateIssue] | None = Field(
        default=None,
        description=(
            "Why the plate is unreadable. A node that captured an image but could not run its "
            'inference sends ["inference_failed"]: at the exit that counts as no capture, so the '
            "card opens the barrier (FR-1.5, R9) instead of holding it. Without it, a capture "
            "with no plate is an unreadable plate and holds the exit (R4). Optional: the mock "
            "and Unity send none."
        ),
    )

    @model_validator(mode="after")
    def _class_matches_type(self) -> "GateEvent":
        if self.vehicle_type is None or self.vehicle_class is None:
            return self
        expected = VEHICLE_TYPE_CLASS[self.vehicle_type]
        if expected is not None and expected is not self.vehicle_class:
            raise ValueError(
                f"vehicle_class {self.vehicle_class.value} contradicts "
                f"vehicle_type {self.vehicle_type.value}"
            )
        return self


# ---------------------------------------------------------------------------
# spl/v1/gate/{gate_id}/card         edge -> srv   QoS1
# ---------------------------------------------------------------------------
class CardEvent(Envelope):
    """An RFID UID presentation.

    session_id is optional: at the moment the driver taps, the gate node has no
    way to know the id the server minted for the PENDING session. When it is
    absent the session engine resolves the session by gate and time window.
    """

    card_uid: str = Field(min_length=1, max_length=32)
    direction: Direction
    session_id: int | None = None


# ---------------------------------------------------------------------------
# spl/v1/gate/{gate_id}/cmd          srv -> edge   QoS1
# ---------------------------------------------------------------------------
class GateCommand(SPModel):
    """Server-issued barrier command. Not an Envelope: the server is not a node."""

    event_id: UUID
    schema_version: int = 1
    ts: datetime
    action: GateAction
    reason: str
    auto_close_s: int | None = Field(default=15, ge=0, le=300)
    session_id: int | None = None


# ---------------------------------------------------------------------------
# spl/v1/gate/{gate_id}/status       edge -> srv   QoS1 RETAINED (also LWT)
# ---------------------------------------------------------------------------
class GateStatus(SPModel):
    """Retained barrier state. Doubles as the gate's LWT topic, so every field
    except online is optional - an LWT payload is written before the facts it
    would describe exist.
    """

    event_id: UUID | None = None
    schema_version: int = 1
    node_id: str | None = None
    ts: datetime | None = None
    sim: bool = False
    online: bool = True
    barrier: BarrierState | None = None
    last_action: GateAction | None = None
    last_reason: str | None = None
    fault_text: str | None = None


# ---------------------------------------------------------------------------
# spl/v1/zone/{zone_id}/slots        edge -> srv   QoS1
# ---------------------------------------------------------------------------
class SlotObservation(SPModel):
    """One slot's reading inside a zone batch.

    slot_id here is the slot *code* (slots.code, e.g. "A1"), not the integer
    primary key - the edge node has no knowledge of database ids. The ingestor
    resolves code to FK.
    """

    slot_id: SlotCode
    state: SlotState
    fill_ratio: Ratio | None = None
    confidence: Ratio | None = None


class ZoneSlots(Envelope):
    """Batch of slot states from one zone camera inference pass."""

    source: Source = Source.CAMERA
    inference_ms: int | None = Field(default=None, ge=0)
    slots: list[SlotObservation] = Field(min_length=1)


# ---------------------------------------------------------------------------
# spl/v1/sensor/{node_id}/readings   edge -> srv   QoS1
# ---------------------------------------------------------------------------
class SensorReading(SPModel):
    slot_id: SlotCode
    sensor_index: int = Field(ge=0)
    distance_mm: int = Field(ge=0, le=65535)
    raw_state: SlotState


class SensorReadings(Envelope):
    """A bay's state as its ultrasonic sensor sees it, with the distance behind it.
    QoS1: sent on a change plus a 60 s keep-alive, so a lost one would leave the bay
    wrong for up to a minute.
    """

    readings: list[SensorReading] = Field(min_length=1)


# ---------------------------------------------------------------------------
# spl/v1/node/{node_id}/health       edge -> srv   QoS1 RETAINED (also LWT)
# ---------------------------------------------------------------------------
class NodeHealth(SPModel):
    """Heartbeat, and the LWT payload.

    The LWT is literally {"online": false} (doc 06 section 5), published by the
    broker on behalf of a node that is already gone - so it can carry neither a
    node id nor a timestamp. Both are therefore optional, and the ingestor fills
    them from the topic and the server clock.
    """

    node_id: str | None = None
    schema_version: int = 1
    ts: datetime | None = None
    sim: bool = False
    online: bool
    fw_version: str | None = None
    ip: str | None = None
    cpu_pct: float | None = Field(default=None, ge=0, le=100)
    mem_pct: float | None = Field(default=None, ge=0, le=100)
    temp_c: float | None = None
    rssi: int | None = None
    uptime_s: int | None = Field(default=None, ge=0)


# ---------------------------------------------------------------------------
# spl/v1/slot/{slot_code}/state      srv -> all    QoS1 RETAINED
# ---------------------------------------------------------------------------
class SlotStateMsg(SPModel):
    """Canonical, server-decided slot state: the collapse of both sources
    according to slots.primary_source. Retained, so a board that connects late
    immediately learns the current state.
    """

    schema_version: int = 1
    slot_id: SlotCode
    zone_id: int
    state: SlotState
    source: Source
    fill_ratio: Ratio | None = None
    distance_mm: int | None = None
    confidence: Ratio | None = None
    updated_at: datetime


# ---------------------------------------------------------------------------
# spl/v1/board/{board_id}/display    srv -> edge   QoS1 RETAINED
# ---------------------------------------------------------------------------
class BoardZone(SPModel):
    id: int
    name: str
    total: int
    free: int
    occupied: int
    unknown: int


class BoardSlot(SPModel):
    code: SlotCode
    state: SlotState


class BoardDisplay(SPModel):
    """What the physical board shows. Counts and slot states only - no plate, no
    card, no session (FR-9.7).
    """

    schema_version: int = 1
    total: int
    free: int
    occupied: int
    unknown: int
    zones: list[BoardZone] = Field(default_factory=list)
    slots: list[BoardSlot] = Field(default_factory=list)
    updated_at: datetime
    stale: bool = False


# ---------------------------------------------------------------------------
# Additions required by FR-5.2 and FR-8.6, absent from the section 5 topic
# table. Flagged in the implementation report rather than slipped in silently.
# ---------------------------------------------------------------------------
class SlotConfig(SPModel):
    """One slot's calibration, as pushed to a zone node."""

    slot_id: SlotCode
    polygon: list[tuple[float, float]] = Field(
        min_length=3, description="Normalised image coords, 0..1"
    )
    primary_source: PrimarySource = PrimarySource.CAMERA
    sonar_node_id: str | None = None
    sonar_index: int | None = Field(default=None, ge=0)
    is_active: bool = True


class ZoneConfig(SPModel):
    """spl/v1/zone/{zone_id}/config - srv -> edge, retained.

    Published whenever an operator saves the calibration editor, so the zone node
    reloads polygons without a restart (FR-5.2).
    """

    schema_version: int = 1
    event_id: UUID
    ts: datetime
    zone_id: int
    camera_url: str | None = None
    tick_interval_s: float = Field(default=3.0, gt=0)
    t_occupied: Ratio = 0.45
    t_free: Ratio = 0.25
    n_of_m: tuple[int, int] = (2, 3)
    slots: list[SlotConfig] = Field(default_factory=list)


class NodeCommand(SPModel):
    """spl/v1/node/{node_id}/cmd - srv -> edge. Backs POST /nodes/{id}/restart."""

    schema_version: int = 1
    event_id: UUID
    ts: datetime
    action: str = Field(pattern=r"^(restart|reload_config|identify)$")
    reason: str | None = None
