"""Recognition tables - plan 4c: what the recognizer saw in an uploaded image,
the operator's label for it, and the saved judging settings."""

from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sp_schemas.enums import ColorName, PlateLineType, VehicleClass, VehicleType
from sqlmodel import Field, SQLModel

from .base import JSONB, TZDateTime, enum_column, utcnow


class Recognition(SQLModel, table=True):
    """One analysed upload. The image file lives under media/recognitions/ and is
    served only by the authenticated image endpoint."""

    __tablename__ = "recognitions"

    id: int | None = Field(default=None, primary_key=True)

    # --- what was uploaded -------------------------------------------------
    created_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False, index=True)
    )
    uploaded_by: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    image_ref: str = Field(sa_column=sa.Column(sa.String(512), nullable=False))
    original_name: str | None = Field(default=None, sa_column=sa.Column(sa.String(255)))
    model_set: str = Field(sa_column=sa.Column(sa.String(16), nullable=False, index=True))
    #: The AnalyzeResult, with embedding_b64 always null.
    analysis: dict = Field(sa_column=sa.Column(JSONB, nullable=False))
    #: The vehicles' float32 vectors in order, 3,072 bytes each. Never sent to the browser.
    embeddings: bytes | None = Field(default=None, sa_column=sa.Column(sa.LargeBinary))

    # --- the main vehicle, denormalised for listing and filtering ----------
    plate_norm: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))
    plate_conf: float | None = Field(default=None, sa_column=sa.Column(sa.Float))
    vehicle_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass))
    )
    vehicle_type: VehicleType | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleType))
    )
    color: ColorName | None = Field(default=None, sa_column=sa.Column(enum_column(ColorName)))

    # --- the label ---------------------------------------------------------
    label_plate: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))
    label_line_type: PlateLineType | None = Field(
        default=None, sa_column=sa.Column(enum_column(PlateLineType))
    )
    label_class: VehicleClass | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleClass))
    )
    label_type: VehicleType | None = Field(
        default=None, sa_column=sa.Column(enum_column(VehicleType))
    )
    label_color: ColorName | None = Field(
        default=None, sa_column=sa.Column(enum_column(ColorName))
    )
    label_unusable: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )
    labelled_by: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    labelled_at: datetime | None = Field(
        default=None, sa_column=sa.Column(TZDateTime, index=True)
    )

    # --- where it went (plan 4d): the gate capture an upload was sent as ----
    sent_gate_id: str | None = Field(default=None, sa_column=sa.Column(sa.String(64)))
    sent_direction: str | None = Field(default=None, sa_column=sa.Column(sa.String(8)))
    sent_event_id: UUID | None = Field(default=None, sa_column=sa.Column(sa.Uuid))
    sent_session_id: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))


class RecognitionSettingsRow(SQLModel, table=True):
    """The one saved RecognitionSettings document. No row means the defaults."""

    __tablename__ = "recognition_settings"
    __table_args__ = (sa.CheckConstraint("id = 1", name="ck_recognition_settings_single_row"),)

    id: int = Field(
        default=1, sa_column=sa.Column(sa.Integer, primary_key=True, autoincrement=False)
    )
    values: dict = Field(sa_column=sa.Column(JSONB, nullable=False))
    updated_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )
    updated_by: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
