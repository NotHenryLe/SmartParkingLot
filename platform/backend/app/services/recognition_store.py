"""Turning a recognizer result into a stored row, and a stored row into the shapes
the API sends - plan 4c, Task 7. No database access here."""

import base64
import hashlib
import struct
from collections.abc import Callable

from sp_schemas.enums import RecognitionField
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

from ..models import Recognition
from .recognition_rules import judge

EMBEDDING_DIM = 768
EMBEDDING_BYTES = EMBEDDING_DIM * 4
_VECTOR = struct.Struct(f"<{EMBEDDING_DIM}f")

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


def _main_plate(plates: list[PlateAnalysis]) -> PlateAnalysis | None:
    return max(plates, key=lambda p: p.det_conf, default=None)


def _main_vehicle(result: AnalyzeResult) -> VehicleAnalysis | None:
    # The subject of the photo is the vehicle that fills most of it.
    return max(result.vehicles, key=lambda v: v.area_frac, default=None)


def main_fields(result: AnalyzeResult) -> dict:
    """The denormalised columns: the main vehicle's class, type and colour, and its
    main plate (the highest ``det_conf``), or a standalone plate when no vehicle was found."""
    vehicle = _main_vehicle(result)
    plate = _main_plate(vehicle.plates if vehicle else result.standalone_plates)
    return {
        "plate_norm": plate.norm if plate else None,
        "plate_conf": plate.conf if plate and plate.norm else None,
        "vehicle_class": vehicle.vehicle_class if vehicle else None,
        "vehicle_type": vehicle.vehicle_type if vehicle else None,
        "color": vehicle.color if vehicle else None,
    }


def image_url(recognition_id: int) -> str:
    return f"/api/v1/recognitions/{recognition_id}/image"


def _label_of(row: Recognition, labeller: str | None) -> RecognitionLabel | None:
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
        label=_label_of(row, labeller),
    )


def _plate_field(result: AnalyzeResult, s: RecognitionSettings) -> FieldResult | None:
    """The plate field of the main vehicle, or of the standalone plate."""
    _, vehicles, standalone = judge(result, s)
    main = _main_vehicle(result)
    if main is not None:
        judgement = vehicles[result.vehicles.index(main)]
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
