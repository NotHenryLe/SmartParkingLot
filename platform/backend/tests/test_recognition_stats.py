"""Measured confidence, pure - plan 4c, Task 9."""

from datetime import UTC, datetime

import pytest
from sp_schemas import (
    CheckStatus,
    ColorName,
    PlateLineType,
    QualityCheck,
    RecognitionField,
    VehicleClass,
    VehicleType,
)
from sp_schemas.recognition import RecognitionLabel, RecognitionSettings

from app.models import Recognition
from app.services.recognition_rules import BUCKETS, compare_results, plate_field
from app.services.recognition_stats import Outcome, aggregate, measured_for, outcomes
from app.services.recognition_store import to_summary

from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis

S = RecognitionSettings()
F = RecognitionField


def label(**fields) -> RecognitionLabel:
    return RecognitionLabel(
        labelled_by=None, labelled_at=datetime(2026, 11, 26, tzinfo=UTC), **fields
    )


def by_field(items: list[Outcome]) -> dict[RecognitionField, Outcome]:
    return {o.field: o for o in items}


def outcome(field=F.PLATE, correct=True, conf=0.9, **kw) -> Outcome:
    base = dict(
        field=field,
        predicted="a",
        truth="a" if correct else "b",
        correct=correct,
        conf=conf,
        statuses={},
        line_type=None,
        char_accuracy=None,
    )
    base.update(kw)
    return Outcome(**base)


def test_outcomes_missing_read_counts_wrong():
    result = analysis(vehicles=[vehicle_analysis(plates=[])])
    got = by_field(outcomes(result, label(plate="51K12345"), S))[F.PLATE]
    assert got.predicted is None
    assert got.truth == "51K12345"
    assert got.correct is False
    assert got.conf == 0.0
    assert got.char_accuracy == 0.0


def test_outcomes_motorbike_has_no_type_outcome():
    result = analysis(
        vehicles=[vehicle_analysis(vehicle_class=VehicleClass.MOTORBIKE, vehicle_type=None)]
    )
    got = by_field(
        outcomes(
            result,
            label(vehicle_class=VehicleClass.MOTORBIKE, color=ColorName.WHITE),
            S,
        )
    )
    assert F.VEHICLE_TYPE not in got
    assert got[F.VEHICLE_CLASS].correct is True
    assert got[F.COLOR].correct is True


def test_outcomes_car_type_and_conf():
    got = by_field(
        outcomes(
            analysis(),
            label(vehicle_class=VehicleClass.CAR, vehicle_type=VehicleType.SUV_CROSSOVER),
            S,
        )
    )
    assert got[F.VEHICLE_TYPE].predicted == "sedan"
    assert got[F.VEHICLE_TYPE].correct is False
    assert got[F.VEHICLE_TYPE].conf == 0.97


def test_outcomes_no_plate_label_and_no_read_is_right():
    result = analysis(vehicles=[], standalone_plates=[])
    got = by_field(outcomes(result, label(), S))[F.PLATE]
    assert got.truth is None
    assert got.predicted is None
    assert got.correct is True
    assert got.line_type is None
    assert got.char_accuracy is None


def test_outcomes_plate_carries_line_type_and_statuses():
    got = by_field(
        outcomes(analysis(), label(plate="51K12345", line_type=PlateLineType.DOUBLE), S)
    )[F.PLATE]
    assert got.correct is True
    assert got.line_type == PlateLineType.DOUBLE
    assert got.char_accuracy == 1.0
    assert got.statuses[QualityCheck.PLATE_WIDTH_PX] == CheckStatus.PASS


def test_outcomes_standalone_plate_is_the_highest_det_conf():
    result = analysis(
        vehicles=[],
        standalone_plates=[
            plate_analysis(det_conf=0.5, norm="11A11111"),
            plate_analysis(det_conf=0.9, norm="51K12345"),
        ],
    )
    assert by_field(outcomes(result, label(plate="51K12345"), S))[F.PLATE].correct is True


def test_outcomes_unusable_label_has_none():
    assert outcomes(analysis(), label(unusable=True), S) == []


def test_aggregate_reliability_has_every_bucket():
    stats = aggregate([[outcome(conf=0.99)]], 0, [])
    rows = [r for r in stats.reliability if r.field == F.COLOR]
    assert [(r.bucket_low, r.bucket_high) for r in rows] == list(BUCKETS)
    assert all(r.n == 0 and r.accuracy is None for r in rows)
    plate_top = [r for r in stats.reliability if r.field == F.PLATE][-1]
    assert (plate_top.n, plate_top.correct) == (1, 1)


def test_aggregate_split_by_line_type():
    rows = [
        [outcome(line_type=PlateLineType.SINGLE, char_accuracy=1.0)],
        [outcome(line_type=PlateLineType.SINGLE, correct=False, char_accuracy=0.5)],
        [outcome(line_type=PlateLineType.DOUBLE, char_accuracy=1.0)],
        [outcome(truth=None, predicted=None, line_type=None)],
    ]
    stats = aggregate(rows, 2, [])
    got = {p.line_type: p for p in stats.plate}
    assert (got[PlateLineType.SINGLE].n, got[PlateLineType.SINGLE].exact) == (2, 1)
    assert got[PlateLineType.SINGLE].char_accuracy == 0.75
    assert got[PlateLineType.DOUBLE].exact == 1
    assert got[None].n == 1
    assert got[None].char_accuracy is None
    assert (stats.n_confirmed, stats.n_unusable, stats.min_n) == (4, 2, 20)


def test_aggregate_by_quality_only_statuses_that_occur():
    rows = [[outcome(statuses={QualityCheck.PLATE_WIDTH_PX: CheckStatus.WARN})]]
    stats = aggregate(rows, 0, [])
    assert [(q.field, q.code, q.status, q.n) for q in stats.by_quality] == [
        (F.PLATE, QualityCheck.PLATE_WIDTH_PX, CheckStatus.WARN, 1)
    ]


def test_confusion_counts():
    car = dict(truth="car")
    rows = [
        [outcome(F.VEHICLE_CLASS, predicted="car", **car)],
        [outcome(F.VEHICLE_CLASS, predicted="car", **car)],
        [outcome(F.VEHICLE_CLASS, correct=False, predicted="motorbike", **car)],
    ]
    matrix = next(m for m in aggregate(rows, 0, []).confusion if m.field == F.VEHICLE_CLASS)
    assert matrix.labels == ["motorbike", "car"]
    assert matrix.counts == [[0, 0], [1, 2]]


def test_confusion_none_prediction_and_type_labels():
    rows = [[outcome(F.VEHICLE_TYPE, correct=False, predicted=None, truth="other")]]
    stats = aggregate(rows, 0, [])
    matrix = next(m for m in stats.confusion if m.field == F.VEHICLE_TYPE)
    assert matrix.labels == ["other", "none"]
    assert matrix.counts == [[0, 1], [0, 0]]


def test_measured_for_not_enough():
    rows = [[outcome(conf=0.9)] for _ in range(12)]
    got = measured_for(aggregate(rows, 0, []), F.PLATE, 0.9)
    assert (got.bucket_low, got.bucket_high) == (0.85, 0.95)
    assert (got.n, got.correct, got.enough) == (12, 12, False)
    assert got.ci_low is not None


def test_measured_for_enough_and_none():
    rows = [[outcome(conf=0.99)] for _ in range(20)]
    stats = aggregate(rows, 0, [])
    assert measured_for(stats, F.PLATE, 1.0).enough is True
    assert measured_for(stats, F.PLATE, None) is None


def test_compare_views_differ_ignores_similarity():
    from sp_schemas import AppearanceVerdict, VehicleView

    from app.services.recognition_rules import compare_results

    front = analysis(vehicles=[vehicle_analysis(view=VehicleView.FRONT)])
    rear = analysis(vehicles=[vehicle_analysis(view=VehicleView.REAR)])
    got = compare_results(1, front, [1.0, 0.0], 2, rear, [0.0, 1.0], S)
    assert got.similarity == 0.0
    assert got.appearance == AppearanceVerdict.MATCH
    assert got.reasons[-1] == "Views differ (front, rear); similarity ignored."


def test_compare_car_against_motorbike_is_not_a_match():
    from sp_schemas import AppearanceVerdict, ColorName, VehicleClass, VehicleView

    from app.services.recognition_rules import compare_results

    car = analysis(vehicles=[vehicle_analysis(view=VehicleView.FRONT, color=ColorName.RED)])
    bike = analysis(
        vehicles=[
            vehicle_analysis(
                view=VehicleView.SIDE,
                color=ColorName.WHITE,
                vehicle_class=VehicleClass.MOTORBIKE,
                vehicle_type=None,
            )
        ]
    )
    got = compare_results(1, car, [1.0, 0.0], 2, bike, [0.0, 1.0], S)
    assert got.class_agree is False
    assert got.type_agree is False
    assert got.appearance == AppearanceVerdict.MISMATCH
    same_colour = analysis(
        vehicles=[
            vehicle_analysis(
                view=VehicleView.SIDE,
                color=ColorName.RED,
                vehicle_class=VehicleClass.MOTORBIKE,
                vehicle_type=None,
            )
        ]
    )
    got = compare_results(1, car, [1.0, 0.0], 2, same_colour, [0.0, 1.0], S)
    assert got.appearance == AppearanceVerdict.MISMATCH


def _with_plate(**plate_overrides):
    return analysis(vehicles=[vehicle_analysis(plates=[plate_analysis(**plate_overrides)])])


def _outcome(a, b):
    return compare_results(1, a, [1.0, 0.0], 2, b, [1.0, 0.0], S).exit_outcome


def test_compare_outcome_open():
    assert _outcome(analysis(), analysis()) == "Barrier would open."


def test_compare_outcome_entry_plate_unreadable():
    got = _outcome(_with_plate(conf=0.1), analysis())
    assert got == "Barrier would hold: entry plate unreadable."


def test_compare_outcome_exit_plate_unreadable():
    got = _outcome(analysis(), _with_plate(conf=0.1))
    assert got == "Barrier would hold: exit plate unreadable."


def test_compare_outcome_plates_differ():
    got = _outcome(analysis(), _with_plate(raw="51K99999", norm="51K99999"))
    assert got == "Barrier would hold: plates differ."


def test_compare_outcome_vehicles_look_different():
    other = analysis(
        vehicles=[vehicle_analysis(color=ColorName.RED, vehicle_type=VehicleType.PICKUP)]
    )
    got = _outcome(analysis(), other)
    assert got == "Barrier would hold: the vehicles look different."


def test_aggregate_plate_without_line_type():
    # Label without a line type: the predicted plate's line type is used.
    got = by_field(outcomes(analysis(), label(plate="51K12345"), S))[F.PLATE]
    assert got.line_type == PlateLineType.SINGLE
    # No label line type and no predicted plate: unknown, so in no per-line row.
    unknown = by_field(
        outcomes(analysis(vehicles=[vehicle_analysis(plates=[])]), label(plate="51K12345"), S)
    )[F.PLATE]
    assert unknown.line_type is None
    no_plate = outcome(truth=None, predicted=None, line_type=None)
    stats = aggregate([[got], [unknown], [no_plate]], 0, [])
    rows = {p.line_type: p for p in stats.plate}
    assert rows[PlateLineType.SINGLE].n == 1
    assert rows[None].n == 1
    assert next(f for f in stats.fields if f.field == F.PLATE).n == 3


def test_confusion_keeps_an_unexpected_label():
    rows = [[outcome(F.VEHICLE_TYPE, correct=False, predicted="scooter", truth="sedan")]]
    matrix = next(m for m in aggregate(rows, 0, []).confusion if m.field == F.VEHICLE_TYPE)
    assert matrix.labels == ["sedan", "scooter"]
    assert matrix.counts == [[0, 1], [0, 0]]


@pytest.mark.parametrize(
    ("result", "shown", "level"),
    [
        (analysis(), "51K-123.45", "high"),
        (analysis(vehicles=[vehicle_analysis(plates=[])]), None, "low"),
        (analysis(vehicles=[], standalone_plates=[plate_analysis()]), "51K-123.45", "high"),
        # No vehicle and no plate: nothing to judge, not even a low level.
        (analysis(vehicles=[], standalone_plates=[]), None, None),
        # Only the main vehicle's plate counts for an upload.
        (
            analysis(
                vehicles=[vehicle_analysis(plates=[])], standalone_plates=[plate_analysis()]
            ),
            None,
            "low",
        ),
    ],
)
def test_an_uploads_summary_plate(result, shown, level):
    row = Recognition(
        id=1,
        created_at=datetime(2026, 11, 26, tzinfo=UTC),
        image_ref="x",
        model_set="m",
        analysis=result.model_dump(mode="json"),
    )
    got = to_summary(row, S)
    assert (got.plate_display, got.plate_level) == (shown, level)


def test_outcomes_follow_the_given_subjects():
    seen = analysis()
    truth = label(plate="51K12345", vehicle_class=VehicleClass.CAR)
    # Left out means the main ones; two Nones mean that nothing was chosen.
    assert [o.correct for o in outcomes(seen, truth, S)] == [True, True]
    nothing = outcomes(seen, truth, S, (None, None))
    assert [o.predicted for o in nothing] == [None, None]


def test_compare_takes_the_given_subjects():
    seen = analysis()
    other = plate_analysis(norm="30A99999", raw="30A99999", display="30A-999.99")
    got = compare_results(1, seen, None, 2, seen, None, S, subjects_b=(None, other))
    assert (got.plate_a, got.plate_b) == ("51K12345", "30A99999")
    assert got.class_agree is None
    got = compare_results(1, seen, None, 2, seen, None, S, subjects_a=(None, None))
    assert (got.plate_a, got.plate_b) == (None, "51K12345")


def test_plate_field_without_a_plate():
    got = plate_field(None, S)
    assert (got.value, got.level, got.reasons) == (None, "low", ["No plate found."])
