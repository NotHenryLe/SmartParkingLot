"""The recognition contract - plan 4c, spec section 16.

The recognizer *measures* (``AnalyzeResult`` and what it holds); the backend
*judges* (the ``*Judgement`` shapes, using ``RecognitionSettings``). Every
threshold that sets a level, a check status or readability lives in
``RecognitionSettings``. These are HTTP shapes, not MQTT ones.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from .api import APIModel
from .enums import (
    VEHICLE_TYPE_CLASS,
    AppearanceVerdict,
    CheckStatus,
    ColorName,
    ConfidenceLevel,
    DetectionOrigin,
    Direction,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    GateCheck,
    PlateBgClass,
    PlateLineType,
    QualityCheck,
    RecognitionField,
    SessionStatus,
    VehicleClass,
    VehicleType,
    VehicleView,
)
from .plate import normalise_plate

#: x1, y1, x2, y2 in pixels.
Box = tuple[float, float, float, float]


# --- Measured by the recognizer ---------------------------------------------


class CharBoxOut(APIModel):
    """One read character; the box is in plate-crop pixels."""

    char: str
    conf: float
    box: Box


class PlateAnalysis(APIModel):
    """The box is in full-resolution image pixels; ``conf`` is 0.0 with no characters."""

    box: Box
    det_conf: float
    raw: str | None
    norm: str | None
    display: str | None
    line_type: PlateLineType | None
    conf: float
    valid: bool
    chars: list[CharBoxOut]
    bg_class: PlateBgClass
    width_px: float
    sharpness: float
    mean_v: float
    clipped_frac: float
    tilt_deg: float | None


class BodyTypeScore(APIModel):
    vehicle_type: VehicleType
    p: float


class VehicleAnalysis(APIModel):
    box: Box
    det_conf: float
    vehicle_class: VehicleClass
    detector_label: str
    also_truck: bool
    vehicle_type: VehicleType | None
    type_conf: float | None
    type_top3: list[BodyTypeScore]
    color: ColorName
    color_hex: str
    color_conf: float
    view: VehicleView
    view_conf: float
    truncated: bool
    area_frac: float
    plates: list[PlateAnalysis]
    #: Base64 of 768 little-endian float32 values, L2-normalised. Never sent to the browser.
    embedding_b64: str | None = None


class AnalyzeResult(APIModel):
    image_width: int
    image_height: int
    working_scale: float
    vehicles: list[VehicleAnalysis]
    standalone_plates: list[PlateAnalysis]
    models: dict[str, str]
    timings_ms: dict[str, float]


class RecognizerHealth(APIModel):
    status: str
    models: dict[str, str]


# --- Judged by the backend --------------------------------------------------


class QualityCheckResult(APIModel):
    code: QualityCheck
    status: CheckStatus
    value: float | None
    threshold: float | None
    message: str


class MeasuredConfidence(APIModel):
    bucket_low: float
    bucket_high: float
    n: int
    correct: int
    ci_low: float | None
    ci_high: float | None
    enough: bool


class FieldResult(APIModel):
    field: RecognitionField
    value: str | None
    conf: float | None
    level: ConfidenceLevel
    reasons: list[str]
    measured: MeasuredConfidence | None = None


class PlateJudgement(APIModel):
    index: int
    checks: list[QualityCheckResult]
    readable: bool


class VehicleJudgement(APIModel):
    index: int
    checks: list[QualityCheckResult]
    plate: PlateJudgement | None
    fields: list[FieldResult]


class StandalonePlateJudgement(APIModel):
    plate: PlateJudgement
    field: FieldResult


def _normalise_label_plate(v: str | None) -> str | None:
    """A valid grammar is not required: the truth may be an unusual plate."""
    if v is None or v == "":
        return None
    norm = normalise_plate(v)
    if norm is None or len(norm) > 12:
        raise ValueError(f"Not a plate: '{v}'")
    return norm


# --- The label --------------------------------------------------------------


class RecognitionLabelIn(APIModel):
    """The admin's truth for one upload. Nothing is required: ``unusable`` stands alone."""

    plate: str | None = None
    line_type: PlateLineType | None = None
    vehicle_class: VehicleClass | None = None
    vehicle_type: VehicleType | None = None
    color: ColorName | None = None
    unusable: bool = False

    @field_validator("plate")
    @classmethod
    def _normalise_plate(cls, v: str | None) -> str | None:
        return _normalise_label_plate(v)

    @model_validator(mode="after")
    def _type_matches_class(self) -> "RecognitionLabelIn":
        if self.vehicle_type is None:
            return self
        if self.vehicle_class == VehicleClass.MOTORBIKE:
            raise ValueError("vehicle_type must be empty when vehicle_class is motorbike")
        implied = VEHICLE_TYPE_CLASS[self.vehicle_type]
        if implied is not None and self.vehicle_class is not None and implied != self.vehicle_class:
            raise ValueError(
                f"vehicle_type '{self.vehicle_type.value}' belongs to class "
                f"'{implied.value}', not vehicle_class '{self.vehicle_class.value}'"
            )
        return self


class RecognitionLabel(RecognitionLabelIn):
    labelled_by: str | None
    labelled_at: datetime


# --- Results ----------------------------------------------------------------


class RecognitionOut(APIModel):
    id: int
    created_at: datetime
    origin: DetectionOrigin
    #: The gate that took the photo; null for an upload, also one sent to a gate.
    gate_id: str | None
    uploaded_by: str | None
    image_url: str
    original_name: str | None
    model_set: str
    analysis: AnalyzeResult
    image_checks: list[QualityCheckResult]
    vehicles: list[VehicleJudgement]
    standalone: list[StandalonePlateJudgement]
    #: The vehicle and plate the gate chose, the plate counted through all plates of the
    #: picture; null for an upload, and where none was chosen.
    subject_vehicle: int | None
    subject_plate: int | None
    label: RecognitionLabel | None


class RecognitionSummary(APIModel):
    id: int
    created_at: datetime
    origin: DetectionOrigin
    gate_id: str | None
    uploaded_by: str | None
    plate_display: str | None
    plate_level: ConfidenceLevel | None
    vehicle_class: VehicleClass | None
    vehicle_type: VehicleType | None
    color: ColorName | None
    labelled: bool
    unusable: bool
    model_set: str


# --- Comparison -------------------------------------------------------------


class CompareIn(APIModel):
    a: int
    b: int


class CompareOut(APIModel):
    a: int
    b: int
    plate_a: str | None
    plate_b: str | None
    plates_match: bool | None
    class_agree: bool | None
    type_agree: bool | None
    color_compatible: bool | None
    similarity: float | None
    view_a: VehicleView | None
    view_b: VehicleView | None
    appearance: AppearanceVerdict
    reasons: list[str]
    #: The exit decision with A as the entry and B as the exit (plan 4d).
    exit_outcome: str | None = None


# --- Gate integration (plan 4d) ---------------------------------------------


class SendToGateIn(APIModel):
    gate_id: str = Field(max_length=64)
    card_uid: str | None = Field(default=None, min_length=1, max_length=32)


class SendToGateOut(APIModel):
    event_id: UUID
    direction: Direction
    session_id: int | None
    status: SessionStatus | None
    held: bool
    hold_reason: ExitHoldReason | None
    message: str


class ReleaseIn(APIModel):
    note: str | None = Field(default=None, max_length=256)
    plate_out: str | None = None

    @field_validator("plate_out")
    @classmethod
    def _normalise_plate_out(cls, v: str | None) -> str | None:
        return _normalise_label_plate(v)


class SimReleaseIn(APIModel):
    gate_id: str = Field(max_length=64)
    card_uid: str = Field(min_length=1, max_length=32)


# --- The gate guard (plan 5a) -----------------------------------------------


class ExitVerdictIn(APIModel):
    #: Required, so an empty body cannot undo an answer by accident; null undoes.
    verdict: ExitVerdict | None
    note: str | None = Field(default=None, max_length=256)


class DuplicateCheckedIn(APIModel):
    note: str | None = Field(default=None, max_length=256)


class GateCheckRow(APIModel):
    """How often one check stopped or warned a vehicle, and what people answered."""

    check: GateCheck
    vehicle_class: VehicleClass | None
    held: int
    warned: int
    right: int
    wrong: int
    unanswered: int
    #: The share of answers that found a false alarm, with its 95 % interval.
    false_share: float | None
    ci_low: float | None
    ci_high: float | None
    median_hold_s: float | None
    outcomes: dict[DuplicateOutcome, int] = {}


class GateCheckGroup(APIModel):
    origin: DetectionOrigin
    rows: list[GateCheckRow]


class GateCheckStats(APIModel):
    groups: list[GateCheckGroup]


# --- Statistics -------------------------------------------------------------


class FieldStats(APIModel):
    field: RecognitionField
    n: int
    correct: int
    accuracy: float | None
    ci_low: float | None
    ci_high: float | None


class PlateLineStats(APIModel):
    line_type: PlateLineType | None
    n: int
    exact: int
    ci_low: float | None
    ci_high: float | None
    char_accuracy: float | None


class BucketStats(APIModel):
    field: RecognitionField
    bucket_low: float
    bucket_high: float
    n: int
    correct: int
    accuracy: float | None
    ci_low: float | None
    ci_high: float | None


class QualityStats(APIModel):
    field: RecognitionField
    code: QualityCheck
    status: CheckStatus
    n: int
    correct: int
    accuracy: float | None
    ci_low: float | None
    ci_high: float | None


class RecognitionConfusion(APIModel):
    """Rows are the truth, columns the prediction."""

    field: RecognitionField
    labels: list[str]
    counts: list[list[int]]


class ModelSetInfo(APIModel):
    model_set: str
    models: dict[str, str]
    n: int
    first_at: datetime
    last_at: datetime


class RecognitionStats(APIModel):
    n_confirmed: int
    n_unusable: int
    min_n: int
    fields: list[FieldStats]
    plate: list[PlateLineStats]
    reliability: list[BucketStats]
    by_quality: list[QualityStats]
    confusion: list[RecognitionConfusion]
    model_sets: list[ModelSetInfo]


# --- Settings ---------------------------------------------------------------

Unit = Annotated[float, Field(ge=0.0, le=1.0)]
NonNeg = Annotated[float, Field(ge=0.0)]


class RecognitionSettings(APIModel):
    """Every threshold the backend judges with (spec section 6.3)."""

    # Levels: at or above *_high is high, at or above *_read is medium, else low.
    plate_read: Unit = 0.70
    plate_high: Unit = 0.85
    class_read: Unit = 0.50
    class_high: Unit = 0.75
    type_read: Unit = 0.85
    type_high: Unit = 0.95
    color_read: Unit = 0.35
    color_high: Unit = 0.60

    # Plate quality.
    plate_width_warn_px: NonNeg = 100
    plate_width_fail_px: NonNeg = 60
    sharpness_warn: NonNeg = 750
    sharpness_fail: NonNeg = 300
    dark_warn: Unit = 0.40
    dark_fail: Unit = 0.25
    overexposed_warn: Unit = 0.35
    overexposed_fail: Unit = 0.60
    tilt_warn_deg: NonNeg = 10
    tilt_fail_deg: NonNeg = 20
    tilt_fail_deg_double: NonNeg = 15

    # Vehicle and image.
    area_frac_warn: Unit = 0.05
    area_frac_fail: Unit = 0.01
    closeup_frac: Unit = 0.85
    short_side_warn_px: NonNeg = 480
    short_side_fail_px: NonNeg = 240
    #: On: a gate does not accept a plate that is on no vehicle (plan 5b).
    require_plate_on_vehicle: bool = True

    # Appearance comparison.
    appearance_low: Unit = 0.70
    appearance_high: Unit = 0.90
    #: Off: two motorbikes that only look different are warned, not held (plan 5a).
    motorbike_similarity_hold: bool = False

    # The unreadable streak (used by plan 4d).
    streak_consecutive: int = 3
    streak_window: int = 10
    streak_share: Unit = 0.5

    @model_validator(mode="after")
    def _ordered(self) -> "RecognitionSettings":
        # (smaller, larger) pairs; each failure names both fields.
        pairs = [
            ("plate_read", "plate_high"),
            ("class_read", "class_high"),
            ("type_read", "type_high"),
            ("color_read", "color_high"),
            ("plate_width_fail_px", "plate_width_warn_px"),
            ("sharpness_fail", "sharpness_warn"),
            ("dark_fail", "dark_warn"),
            ("area_frac_fail", "area_frac_warn"),
            ("short_side_fail_px", "short_side_warn_px"),
            ("overexposed_warn", "overexposed_fail"),
            ("tilt_warn_deg", "tilt_fail_deg_double"),
            ("tilt_fail_deg_double", "tilt_fail_deg"),
        ]
        for low, high in pairs:
            if getattr(self, low) > getattr(self, high):
                raise ValueError(f"{low} must not exceed {high}")
        if not self.appearance_low < self.appearance_high:
            raise ValueError("appearance_low must be below appearance_high")
        if not 1 <= self.streak_consecutive <= self.streak_window:
            raise ValueError("streak_consecutive must be between 1 and streak_window")
        return self
