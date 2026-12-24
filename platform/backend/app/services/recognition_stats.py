"""Measured confidence - plan 4c, Task 9. What the recognizer got right against the
admin's labels, by field, confidence bucket, quality check and class. Pure: no database."""

from dataclasses import dataclass

from sp_schemas import (
    VEHICLE_TYPE_CLASS,
    CheckStatus,
    ColorName,
    PlateLineType,
    QualityCheck,
    RecognitionField,
    VehicleClass,
    VehicleType,
)
from sp_schemas.recognition import (
    AnalyzeResult,
    BucketStats,
    FieldStats,
    MeasuredConfidence,
    ModelSetInfo,
    PlateAnalysis,
    PlateLineStats,
    QualityStats,
    RecognitionConfusion,
    RecognitionLabel,
    RecognitionSettings,
    RecognitionStats,
    VehicleAnalysis,
)

from .recognition_rules import (
    BUCKETS,
    bucket_of,
    char_accuracy,
    check_image,
    check_plate,
    check_vehicle,
    main_subjects,
    wilson,
)

#: A measured line is called reliable only with at least this many labelled cases.
MIN_N = 20
NONE_LABEL = "none"

_CAR_TYPES = [t for t in VehicleType if VEHICLE_TYPE_CLASS[t] == VehicleClass.CAR]
_CONFUSION_LABELS: dict[RecognitionField, list[str]] = {
    RecognitionField.VEHICLE_CLASS: [c.value for c in VehicleClass],
    RecognitionField.VEHICLE_TYPE: [t.value for t in _CAR_TYPES] + [VehicleType.OTHER.value],
    RecognitionField.COLOR: [c.value for c in ColorName],
}


@dataclass(frozen=True)
class Outcome:
    """One field of one labelled recognition: what was read, what is true, how sure it was."""

    field: RecognitionField
    predicted: str | None
    truth: str | None
    correct: bool
    conf: float
    statuses: dict[QualityCheck, CheckStatus]
    line_type: PlateLineType | None
    char_accuracy: float | None


def _truth_line_type(label: RecognitionLabel, plate) -> PlateLineType | None:
    """The labelled line type, else the predicted plate's, else unknown."""
    if label.line_type is not None:
        return label.line_type
    return plate.line_type if plate else None


def outcomes(
    analysis: AnalyzeResult,
    label: RecognitionLabel,
    s: RecognitionSettings,
    subjects: tuple[VehicleAnalysis | None, PlateAnalysis | None] | None = None,
) -> list[Outcome]:
    """One outcome per field the label states; none for an unusable label. ``subjects`` is
    the vehicle and plate the photo is about; left out, they are the main ones."""
    if label.unusable:
        return []
    vehicle, plate = main_subjects(analysis) if subjects is None else subjects
    image_checks = check_image(analysis.image_width, analysis.image_height, s)
    result: list[Outcome] = []

    # A plate label always states the plate: None means no plate is visible.
    predicted = plate.norm if plate else None
    truth = label.plate
    result.append(
        Outcome(
            field=RecognitionField.PLATE,
            predicted=predicted,
            truth=truth,
            correct=predicted == truth,
            conf=plate.conf if plate else 0.0,
            statuses={c.code: c.status for c in check_plate(plate, s)} if plate else {},
            line_type=_truth_line_type(label, plate) if truth is not None else None,
            char_accuracy=char_accuracy(predicted, truth) if truth is not None else None,
        )
    )

    checks = (check_vehicle(vehicle, s) if vehicle else []) + image_checks
    statuses = {c.code: c.status for c in checks}

    def vehicle_outcome(
        field: RecognitionField, predicted: str | None, truth: str, conf: float | None
    ) -> None:
        result.append(
            Outcome(
                field=field,
                predicted=predicted,
                truth=truth,
                correct=predicted == truth,
                conf=conf or 0.0,
                statuses=statuses,
                line_type=None,
                char_accuracy=None,
            )
        )

    if label.vehicle_class is not None:
        vehicle_outcome(
            RecognitionField.VEHICLE_CLASS,
            vehicle.vehicle_class.value if vehicle else None,
            label.vehicle_class.value,
            vehicle.det_conf if vehicle else None,
        )
    if label.vehicle_class == VehicleClass.CAR and label.vehicle_type is not None:
        vehicle_outcome(
            RecognitionField.VEHICLE_TYPE,
            vehicle.vehicle_type.value if vehicle and vehicle.vehicle_type else None,
            label.vehicle_type.value,
            vehicle.type_conf if vehicle else None,
        )
    if label.color is not None:
        vehicle_outcome(
            RecognitionField.COLOR,
            vehicle.color.value if vehicle else None,
            label.color.value,
            vehicle.color_conf if vehicle else None,
        )
    return result


def _ratio(correct: int, n: int) -> tuple[float | None, float | None, float | None]:
    """The accuracy and its Wilson interval; all None with no cases."""
    interval = wilson(correct, n)
    if interval is None:
        return None, None, None
    return correct / n, interval[0], interval[1]


def aggregate(
    rows: list[list[Outcome]], n_unusable: int, model_sets: list[ModelSetInfo]
) -> RecognitionStats:
    every = [o for row in rows for o in row]

    fields = []
    reliability = []
    by_quality = []
    for field in RecognitionField:
        mine = [o for o in every if o.field == field]
        accuracy, low, high = _ratio(sum(o.correct for o in mine), len(mine))
        fields.append(
            FieldStats(
                field=field,
                n=len(mine),
                correct=sum(o.correct for o in mine),
                accuracy=accuracy,
                ci_low=low,
                ci_high=high,
            )
        )
        for bucket_low, bucket_high in BUCKETS:
            in_bucket = [o for o in mine if bucket_of(o.conf) == (bucket_low, bucket_high)]
            correct = sum(o.correct for o in in_bucket)
            accuracy, low, high = _ratio(correct, len(in_bucket))
            reliability.append(
                BucketStats(
                    field=field,
                    bucket_low=bucket_low,
                    bucket_high=bucket_high,
                    n=len(in_bucket),
                    correct=correct,
                    accuracy=accuracy,
                    ci_low=low,
                    ci_high=high,
                )
            )
        for code in QualityCheck:
            for status in CheckStatus:
                matching = [o for o in mine if o.statuses.get(code) == status]
                if not matching:
                    continue
                correct = sum(o.correct for o in matching)
                accuracy, low, high = _ratio(correct, len(matching))
                by_quality.append(
                    QualityStats(
                        field=field,
                        code=code,
                        status=status,
                        n=len(matching),
                        correct=correct,
                        accuracy=accuracy,
                        ci_low=low,
                        ci_high=high,
                    )
                )

    plates = [o for o in every if o.field == RecognitionField.PLATE]
    plate_lines = []
    for line_type in (PlateLineType.SINGLE, PlateLineType.DOUBLE, None):
        # None is the no-plate truth; a labelled plate of unknown line type is in no row.
        mine = [
            o
            for o in plates
            if (o.truth is None if line_type is None else o.line_type == line_type)
        ]
        if not mine:
            continue
        exact = sum(o.correct for o in mine)
        _, low, high = _ratio(exact, len(mine))
        accuracies = [o.char_accuracy for o in mine if o.char_accuracy is not None]
        plate_lines.append(
            PlateLineStats(
                line_type=line_type,
                n=len(mine),
                exact=exact,
                ci_low=low,
                ci_high=high,
                char_accuracy=sum(accuracies) / len(accuracies) if accuracies else None,
            )
        )

    return RecognitionStats(
        n_confirmed=len(rows),
        n_unusable=n_unusable,
        min_n=MIN_N,
        fields=fields,
        plate=plate_lines,
        reliability=reliability,
        by_quality=by_quality,
        confusion=[_confusion(field, every) for field in _CONFUSION_LABELS],
        model_sets=model_sets,
    )


def _confusion(field: RecognitionField, every: list[Outcome]) -> RecognitionConfusion:
    mine = [o for o in every if o.field == field]
    pairs = [(o.truth or NONE_LABEL, o.predicted or NONE_LABEL) for o in mine]
    present = {label for pair in pairs for label in pair}
    known = _CONFUSION_LABELS[field] + [NONE_LABEL]
    # A label outside the taxonomy (say, a motorbike type read for a car) is kept, after the
    # known ones in first-seen order, rather than failing every result of its model set.
    unexpected = list(dict.fromkeys(x for pair in pairs for x in pair if x not in known))
    labels = [label for label in known if label in present] + unexpected
    index = {label: i for i, label in enumerate(labels)}
    counts = [[0] * len(labels) for _ in labels]
    for truth, predicted in pairs:
        counts[index[truth]][index[predicted]] += 1
    return RecognitionConfusion(field=field, labels=labels, counts=counts)


def measured_for(
    stats: RecognitionStats, field: RecognitionField, conf: float | None
) -> MeasuredConfidence | None:
    """How often this field was right at this confidence, from the labelled history."""
    if conf is None:
        return None
    low, high = bucket_of(conf)
    row = next(
        (
            r
            for r in stats.reliability
            if r.field == field and (r.bucket_low, r.bucket_high) == (low, high)
        ),
        None,
    )
    if row is None:
        return None
    return MeasuredConfidence(
        bucket_low=row.bucket_low,
        bucket_high=row.bucket_high,
        n=row.n,
        correct=row.correct,
        ci_low=row.ci_low,
        ci_high=row.ci_high,
        enough=row.n >= stats.min_n,
    )
