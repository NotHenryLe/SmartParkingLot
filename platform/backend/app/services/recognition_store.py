"""Turning a recognizer result into a stored row, and a stored row into the shapes
the API sends - plan 4c, Task 7. Nothing here runs a query; newest_detection and recognition_of
build a column for the caller's."""

import base64
import hashlib
import struct
from collections.abc import Callable

from sp_schemas.enums import DetectionOrigin, Direction, RecognitionField
from sp_schemas.recognition import (
    AnalyzeResult,
    FieldResult,
    MeasuredConfidence,
    RecognitionLabel,
    RecognitionOut,
    RecognitionSettings,
    RecognitionSummary,
    VehicleAnalysis,
)
from sqlalchemy import ColumnElement, ScalarSelect, select
from sqlalchemy.orm import InstrumentedAttribute

from ..models import Detection, ParkingSession, Recognition
from .gate_subject import all_plates
from .recognition_rules import Subjects, judge, main_subjects, plate_field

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


def subjects_of(row: Recognition, analysis: AnalyzeResult) -> Subjects:
    """What a stored photo is about: a gate camera's by the choice stored with it, an upload by
    its main vehicle and plate, also after it was sent to a gate."""
    if row.origin is not DetectionOrigin.CAMERA:
        return main_subjects(analysis)
    vehicle, _ = gate_choice(row, analysis)
    plate = None if row.subject_plate is None else all_plates(analysis)[row.subject_plate]
    return vehicle, plate


def vector_of(row: Recognition, analysis: AnalyzeResult) -> list[float] | None:
    """The stored vector of the vehicle ``subjects_of`` gives; an upload's main vehicle is the
    first one stored."""
    if row.origin is not DetectionOrigin.CAMERA:
        return embedding_at(row.embeddings, 0)
    return gate_choice(row, analysis)[1]


def newest_detection[T](
    column: InstrumentedAttribute[T], direction: Direction, *where: ColumnElement[bool]
) -> ScalarSelect[T]:
    """A column for a query on ParkingSession: `column` of the session's newest detection on one
    side, of those that `where` lets through.

    Two SELECTs, which OFFSET 0 keeps the planner from merging, so that it has to find the
    session's detections first and sort them after. As one, with ORDER BY ts LIMIT 1, it may walk
    back through every week until it meets a detection of this session. It did while the newest
    week was almost empty, and a session that has none then costs a read of the whole table
    (tests/test_db_detection_lookups.py).
    """
    found = (
        select(column.label("value"), Detection.ts.label("at"))
        .where(
            Detection.session_id == ParkingSession.id,
            Detection.direction == direction.value,
            *where,
        )
        .correlate(ParkingSession)
        .offset(0)
        .subquery()
    )
    return select(found.c.value).order_by(found.c.at.desc()).limit(1).scalar_subquery()


def recognition_of(direction: Direction) -> ScalarSelect[int]:
    """A column for a query on ParkingSession: the recognition id of the session's newest
    detection on one side, if it came from one."""
    return newest_detection(
        Detection.recognition_id, direction, Detection.recognition_id.is_not(None)
    )


#: The width of the plate_norm column; a longer read stays in the analysis JSON only.
PLATE_NORM_MAX = 16
#: The width of detections.plate_text and vehicles.plate_text.
PLATE_TEXT_MAX = 24


def main_fields(
    result: AnalyzeResult,
    subjects: Subjects | None = None,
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


def _gate_of(row: Recognition) -> str | None:
    """The gate that took the photo. An upload sent to a gate was not taken by it."""
    return row.sent_gate_id if row.origin is DetectionOrigin.CAMERA else None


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
    camera = row.origin is DetectionOrigin.CAMERA
    return RecognitionOut(
        id=row.id,
        created_at=row.created_at,
        origin=row.origin,
        gate_id=_gate_of(row),
        subject_vehicle=row.subject_vehicle if camera else None,
        subject_plate=row.subject_plate if camera else None,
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


def to_summary(
    row: Recognition, s: RecognitionSettings, *, uploader: str | None = None
) -> RecognitionSummary:
    vehicle, plate = subjects_of(row, AnalyzeResult.model_validate(row.analysis))
    # With no vehicle and no plate there is nothing to judge, so not even a low level.
    field = plate_field(plate, s) if vehicle or plate else None
    return RecognitionSummary(
        id=row.id,
        created_at=row.created_at,
        origin=row.origin,
        gate_id=_gate_of(row),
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
