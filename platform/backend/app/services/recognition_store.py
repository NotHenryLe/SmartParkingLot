"""Turning a recognizer result into a stored row, and a stored row into the shapes
the API sends - plan 4c, Task 7. Nothing here runs a query; recognition_of builds a column
for the caller's."""

import base64
import hashlib
import struct
from collections.abc import Callable

from sp_schemas.enums import DetectionOrigin, Direction, RecognitionField
from sp_schemas.recognition import (
    AnalyzeResult,
    FieldResult,
    MeasuredConfidence,
    PlateAnalysis,
    RecognitionLabel,
    RecognitionOut,
    RecognitionSettings,
    RecognitionSummary,
    VehicleAnalysis,
)
from sqlalchemy import ScalarSelect, select

from ..models import Detection, ParkingSession, Recognition
from .gate_subject import all_plates
from .recognition_rules import judge, main_subjects

EMBEDDING_DIM = 768
EMBEDDING_BYTES = EMBEDDING_DIM * 4
_VECTOR = struct.Struct(f"<{EMBEDDING_DIM}f")

#: The ``model_set`` of a gate's photo the recognizer did not answer for.
NOT_ANALYSED = "none"

#: Looks up the measured accuracy of a field at a confidence (Task 9 supplies it).
Measured = Callable[[RecognitionField, float], MeasuredConfidence | None]


def model_set_of(models: dict[str, str]) -> str:
    """The first 12 hex digits of the SHA-256 of the sorted ``role=version`` lines."""
    lines = sorted(f"{role}={version}" for role, version in models.items())
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:12]


def split_embeddings(result: AnalyzeResult) -> tuple[AnalyzeResult, bytes | None]:
    """A copy with every ``embedding_b64`` removed, and the vectors joined in order."""
    chunks: list[bytes] = []
    vehicles = []
    for vehicle in result.vehicles:
        if vehicle.embedding_b64 is not None:
            raw = base64.b64decode(vehicle.embedding_b64)
            if len(raw) != EMBEDDING_BYTES:
                raise ValueError(f"An embedding must be {EMBEDDING_BYTES} bytes, not {len(raw)}")
            chunks.append(raw)
        vehicles.append(vehicle.model_copy(update={"embedding_b64": None}))
    stripped = result.model_copy(update={"vehicles": vehicles})
    return stripped, b"".join(chunks) or None


def embedding_at(blob: bytes | None, index: int) -> list[float] | None:
    """The ``index``-th stored vector, or None when there is none."""
    start = index * EMBEDDING_BYTES
    if blob is None or index < 0 or len(blob) < start + EMBEDDING_BYTES:
        return None
    return list(_VECTOR.unpack_from(blob, start))


def gate_choice(
    row: Recognition, analysis: AnalyzeResult
) -> tuple[VehicleAnalysis | None, list[float] | None]:
    """The vehicle this photo was judged on at a gate, with its own vector; nothing when none
    was chosen. An index the analysis does not hold raises IndexError."""
    index = row.subject_vehicle
    if index is None:
        return None, None
    return analysis.vehicles[index], embedding_at(row.embeddings, index)


def subjects_of(
    row: Recognition, analysis: AnalyzeResult
) -> tuple[VehicleAnalysis | None, PlateAnalysis | None]:
    """What a stored photo is about: a gate camera's by the choice stored with it, an upload by
    its main vehicle and plate, also after it was sent to a gate."""
    if row.origin is not DetectionOrigin.CAMERA:
        return main_subjects(analysis)
    vehicle, _ = gate_choice(row, analysis)
    plate = None if row.subject_plate is None else all_plates(analysis)[row.subject_plate]
    return vehicle, plate


def recognition_of(direction: Direction) -> ScalarSelect[int]:
    """A column for a query on ParkingSession: the recognition id of the session's detection on
    one side, if it came from one. The newest at an entry. The oldest at an exit: that is the one
    the exit was judged on, and what came later was only linked to it (plan 5b)."""
    return (
        select(Detection.recognition_id)
        .where(
            Detection.session_id == ParkingSession.id,
            Detection.direction == direction.value,
            Detection.recognition_id.is_not(None),
        )
        .order_by(Detection.ts.desc() if direction is Direction.ENTRY else Detection.ts)
        .limit(1)
        .scalar_subquery()
    )


def judged_exit_capture(column) -> ScalarSelect:
    """A column of the exit capture the session was judged on, for a query on ParkingSession.
    NULL when it was judged without one: a photo that came later has another image."""
    return (
        select(column)
        .where(
            Detection.session_id == ParkingSession.id,
            Detection.direction == Direction.EXIT.value,
            Detection.image_ref.is_not_distinct_from(ParkingSession.image_out_ref),
        )
        .order_by(Detection.ts.desc())
        .limit(1)
        .scalar_subquery()
    )


#: The width of the plate_norm column; a longer read stays in the analysis JSON only.
PLATE_NORM_MAX = 16
#: The width of detections.plate_text and vehicles.plate_text.
PLATE_TEXT_MAX = 24


def main_fields(
    result: AnalyzeResult,
    subjects: tuple[VehicleAnalysis | None, PlateAnalysis | None] | None = None,
) -> dict:
    """The denormalised columns: the class, type and colour of the vehicle the photo is about,
    and its plate. ``subjects`` is that vehicle and plate; left out, they are the main ones."""
    vehicle, plate = main_subjects(result) if subjects is None else subjects
    norm = plate.norm if plate and len(plate.norm or "") <= PLATE_NORM_MAX else None
    return {
        "plate_norm": norm,
        "plate_conf": plate.conf if plate and norm else None,
        "vehicle_class": vehicle.vehicle_class if vehicle else None,
        "vehicle_type": vehicle.vehicle_type if vehicle else None,
        "color": vehicle.color if vehicle else None,
    }


def image_url(recognition_id: int) -> str:
    return f"/api/v1/recognitions/{recognition_id}/image"


def label_of(row: Recognition, labeller: str | None) -> RecognitionLabel | None:
    if row.labelled_at is None:
        return None
    return RecognitionLabel(
        plate=row.label_plate,
        line_type=row.label_line_type,
        vehicle_class=row.label_class,
        vehicle_type=row.label_type,
        color=row.label_color,
        unusable=row.label_unusable,
        labelled_by=labeller,
        labelled_at=row.labelled_at,
    )


def _with_measured(field: FieldResult, measured: Measured | None) -> FieldResult:
    if measured is None or field.conf is None:
        return field
    return field.model_copy(update={"measured": measured(field.field, field.conf)})


def to_out(
    row: Recognition,
    s: RecognitionSettings,
    measured: Measured | None = None,
    *,
    uploader: str | None = None,
    labeller: str | None = None,
) -> RecognitionOut:
    """The row judged under ``s``. ``uploader`` and ``labeller`` are user names."""
    analysis = AnalyzeResult.model_validate(row.analysis)
    image_checks, vehicles, standalone = judge(analysis, s)
    for vehicle in vehicles:
        vehicle.fields = [_with_measured(f, measured) for f in vehicle.fields]
    for item in standalone:
        item.field = _with_measured(item.field, measured)
    return RecognitionOut(
        id=row.id,
        created_at=row.created_at,
        uploaded_by=uploader,
        image_url=image_url(row.id),
        original_name=row.original_name,
        model_set=row.model_set,
        analysis=analysis,
        image_checks=image_checks,
        vehicles=vehicles,
        standalone=standalone,
        label=label_of(row, labeller),
    )


def _plate_field(result: AnalyzeResult, s: RecognitionSettings) -> FieldResult | None:
    """The plate field of the main vehicle, or of the standalone plate."""
    _, vehicles, standalone = judge(result, s)
    if result.vehicles:
        judgement = vehicles[0]
        return next((f for f in judgement.fields if f.field == RecognitionField.PLATE), None)
    return standalone[0].field if standalone else None


def to_summary(
    row: Recognition, s: RecognitionSettings, *, uploader: str | None = None
) -> RecognitionSummary:
    analysis = AnalyzeResult.model_validate(row.analysis)
    field = _plate_field(analysis, s)
    return RecognitionSummary(
        id=row.id,
        created_at=row.created_at,
        uploaded_by=uploader,
        plate_display=field.value if field else None,
        plate_level=field.level if field else None,
        vehicle_class=row.vehicle_class,
        vehicle_type=row.vehicle_type,
        color=row.color,
        labelled=row.labelled_at is not None,
        unusable=row.label_unusable,
        model_set=row.model_set,
    )
