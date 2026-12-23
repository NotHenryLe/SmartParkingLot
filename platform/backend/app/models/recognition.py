"""Recognition tables - plan 4c: what the recognizer saw in an uploaded image,
the operator's label for it, and the saved judging settings."""

from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sp_schemas.enums import (
    ColorName,
    DetectionOrigin,
    PlateLineType,
    VehicleClass,
    VehicleType,
)
from sqlmodel import Field, SQLModel

from .base import JSONB, TZDateTime, enum_column, utcnow


class Recognition(SQLModel, table=True):
    """One analysed photo, uploaded or from a gate camera. The image file lives under
    media/recognitions/ and is served only by the authenticated image endpoint."""

    __tablename__ = "recognitions"
    #: One event makes one camera photo, however often the gate sends it (plan 5b).
    __table_args__ = (
        sa.Index(
            "uq_recognitions_camera_event",
            "sent_event_id",
            unique=True,
            postgresql_where=sa.text("origin = 'camera'"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)

    # --- what was uploaded -------------------------------------------------
    #: A person's upload, or a gate camera's photo (plan 5b).
    origin: DetectionOrigin = Field(
        default=DetectionOrigin.UPLOAD,
        sa_column=sa.Column(
            enum_column(DetectionOrigin),
            nullable=False,
            server_default=DetectionOrigin.UPLOAD.value,
        ),
    )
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

    # --- what the photo is about (plan 5b) ---------------------------------
    #: The index of the chosen vehicle in analysis["vehicles"]; empty means no
    #: vehicle was chosen.
    subject_vehicle: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))
    #: The index of the chosen plate, counted through all plates of the picture
    #: (each vehicle's in order, then those on no vehicle): a plate chosen for a
    #: motorbike can be listed under the car behind it.
    subject_plate: int | None = Field(default=None, sa_column=sa.Column(sa.Integer))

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
    #: For a camera's photo they name the gate that took it and the event it made.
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
