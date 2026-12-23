"""Hypertables - doc 06 section 4.2.

Every table here is converted to a TimescaleDB hypertable in migration 0001.
Primary keys are composite and always include ts, because Timescale requires
the partitioning column in every unique index.
"""

from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sp_schemas.enums import ColorName, DetectionOrigin, SlotState, Source, VehicleType
from sqlmodel import Field, SQLModel

from .base import JSONB, TZDateTime, enum_column


class SlotEvent(SQLModel, table=True):
    """AD-3: BOTH sensing sources write here and neither overwrites the other.

    This table is what makes lecturer requirement #5 a SQL query instead of a
    separate experiment. Any UPSERT that lets one source replace another's row
    breaks the comparison - see doc 06 rule 2.

    Written on state change plus a 60 s keep-alive, never on every tick
    (doc 06 section 4.3).
    """

    __tablename__ = "slot_events"

    ts: datetime = Field(sa_column=sa.Column(TZDateTime, primary_key=True, nullable=False))
    slot_id: int = Field(sa_column=sa.Column(sa.Integer, primary_key=True, nullable=False))
    source: Source = Field(
        sa_column=sa.Column(enum_column(Source), primary_key=True, nullable=False)
    )
    event_id: UUID = Field(sa_column=sa.Column(sa.Uuid, primary_key=True, nullable=False))
    state: SlotState = Field(sa_column=sa.Column(enum_column(SlotState), nullable=False))
    fill_ratio: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    distance_mm: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    confidence: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    node_id: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    sim: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )
    #: Set only on source='ground_truth' rows, where an operator explains what
    #: they were looking at.
    note: str | None = Field(default=None, sa_column=sa.Column(sa.String(256)))


class SensorReadingRow(SQLModel, table=True):
    """Raw ultrasonic distances, before any filtering. Kept 30 days so the
    report can plot the distance step over a park/leave event (Phase 4 DoD).
    """

    __tablename__ = "sensor_readings"

    ts: datetime = Field(sa_column=sa.Column(TZDateTime, primary_key=True, nullable=False))
    node_id: str = Field(sa_column=sa.Column(sa.String(64), primary_key=True, nullable=False))
    sensor_index: int = Field(sa_column=sa.Column(sa.Integer, primary_key=True, nullable=False))
    slot_id: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    distance_mm: int = Field(sa_column=sa.Column(sa.Integer, nullable=False))
    raw_state: SlotState = Field(sa_column=sa.Column(enum_column(SlotState), nullable=False))
    sim: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )


class Detection(SQLModel, table=True):
    """One gate capture result.

    event_id is not listed in section 4.2 but is required to give the hypertable
    a primary key and to satisfy the idempotency rule (doc 06 rule 5); flagged
    in the implementation report.
    """

    __tablename__ = "detections"

    ts: datetime = Field(sa_column=sa.Column(TZDateTime, primary_key=True, nullable=False))
    event_id: UUID = Field(sa_column=sa.Column(sa.Uuid, primary_key=True, nullable=False))
    gate_id: str = Field(sa_column=sa.Column(sa.String(64), nullable=False))
    session_id: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    direction: str | None = Field(default=None, sa_column=sa.Column(sa.String(8)))
    plate_text: str | None = Field(default=None, sa_column=sa.Column(sa.String(24)))
    plate_norm: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))
    plate_conf: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    vehicle_type: VehicleType | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleType))
    )
    type_conf: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    color_name: ColorName | None = Field(default=None, sa_column=sa.Column(enum_column(ColorName)))
    color_hex: str | None = Field(default=None, sa_column=sa.Column(sa.String(7)))
    bbox: dict | None = Field(default=None, sa_column=sa.Column(JSONB))
    image_ref: str | None = Field(default=None, sa_column=sa.Column(sa.String(512)))
    sim: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )
    #: Plan 4d: a gate camera's capture, or an upload sent to a gate.
    origin: DetectionOrigin = Field(
        default=DetectionOrigin.CAMERA,
        sa_column=sa.Column(
            enum_column(DetectionOrigin),
            nullable=False,
            server_default=DetectionOrigin.CAMERA.value,
        ),
    )
    #: The recognitions.id of an upload or a camera's photo. A plain integer, no
    #: foreign key: the hypertable outlives expired photos.
    recognition_id: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    #: PlateIssue values for the capture (R9 reads inference_failed here).
    plate_issues: list | None = Field(default=None, sa_column=sa.Column(JSONB))


class NodeHealthRow(SQLModel, table=True):
    __tablename__ = "node_health"

    ts: datetime = Field(sa_column=sa.Column(TZDateTime, primary_key=True, nullable=False))
    node_id: str = Field(sa_column=sa.Column(sa.String(64), primary_key=True, nullable=False))
    online: bool = Field(default=True, sa_column=sa.Column(sa.Boolean, nullable=False))
    cpu_pct: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    mem_pct: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    temp_c: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    rssi: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    fw_version: str | None = Field(default=None, sa_column=sa.Column(sa.String(32)))
