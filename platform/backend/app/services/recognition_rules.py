"""Judging a recognizer result - plan 4c, spec section 6.

The recognizer measures; this module judges, using ``RecognitionSettings``. Every
function is pure (math only: no database, no FastAPI, no NumPy), so the upload route,
the stats and the comparison all judge the same way.
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sp_schemas import (
    VEHICLE_TYPE_CLASS,
    AppearanceVerdict,
    CheckStatus,
    ColorName,
    ConfidenceLevel,
    PlateIssue,
    QualityCheck,
    RecognitionField,
    VehicleClass,
    VehicleType,
    VehicleView,
)
from sp_schemas.colours import colours_compatible
from sp_schemas.enums import CardKind, PlateSource
from sp_schemas.plate import format_plate, is_valid_plate, plates_match
from sp_schemas.recognition import (
    AnalyzeResult,
    CompareOut,
    FieldResult,
    PlateAnalysis,
    PlateJudgement,
    QualityCheckResult,
    RecognitionSettings,
    StandalonePlateJudgement,
    VehicleAnalysis,
    VehicleJudgement,
)

from app.services.session_rules import EntryFacts, ExitFacts, exit_decision, outcome_sentence

if TYPE_CHECKING:
    # Never at run time: ml/ imports this module where there are no database packages.
    from app.models import ParkingSession

_PASS, _WARN, _FAIL = CheckStatus.PASS, CheckStatus.WARN, CheckStatus.FAIL
_SEVERITY = {_PASS: 0, _WARN: 1, _FAIL: 2}

#: Confidence buckets of the reliability table; lower-inclusive, the last includes 1.0.
BUCKETS: tuple[tuple[float, float], ...] = (
    (0.0, 0.5),
    (0.5, 0.7),
    (0.7, 0.85),
    (0.85, 0.95),
    (0.95, 1.0),
)

#: The vehicle and the plate a photo is about, each None when there is none.
Subjects = tuple[VehicleAnalysis | None, PlateAnalysis | None]

NO_PLATE_REASON = "No plate found."
BAD_GRAMMAR_REASON = "Plate does not follow the Vietnamese plate grammar."
OTHER_BODY_TYPE_REASON = "No body type reached the classifier's threshold."
MOTORBIKE_COLOUR_CAP = "Motorbike colour is capped at medium until labelled data calibrates it."
CLOSE_UP_COLOUR_CAP = "The vehicle fills the frame; white balance can grey a close-up."
NO_VEHICLE_REASON = "No vehicle could be chosen in one of the photos."
MOTORBIKE_SIMILARITY_REASON = "Motorbikes only warn on similarity."
MISSING_ATTRIBUTE_REASON = "Colour or body type is missing; the vehicles were not compared."


# --- Quality checks -----------------------------------------------------------------


def _low_is_worse(value: float, warn: float, fail: float) -> CheckStatus:
    if value < fail:
        return _FAIL
    if value < warn:
        return _WARN
    return _PASS


def _high_is_worse(value: float, warn: float, fail: float) -> CheckStatus:
    if value > fail:
        return _FAIL
    if value > warn:
        return _WARN
    return _PASS


def _result(
    code: QualityCheck,
    status: CheckStatus,
    value: float,
    warn: float,
    fail: float,
    message: str,
) -> QualityCheckResult:
    """``threshold`` is the one the value crossed: the fail line on a fail, else the warn line."""
    return QualityCheckResult(
        code=code,
        status=status,
        value=value,
        threshold=fail if status == _FAIL else warn,
        message=message,
    )


def _brightness(plate: PlateAnalysis, s: RecognitionSettings) -> QualityCheckResult:
    dark = _low_is_worse(plate.mean_v, s.dark_warn, s.dark_fail)
    glare = _high_is_worse(plate.clipped_frac, s.overexposed_warn, s.overexposed_fail)
    code = QualityCheck.PLATE_BRIGHTNESS
    # On a tie dark wins.
    if _SEVERITY[glare] > _SEVERITY[dark]:
        message = (
            f"{plate.clipped_frac:.0%} of the plate is blown out by glare "
            f"({s.overexposed_warn:.0%} or less reads well)."
        )
        return _result(
            code, glare, plate.clipped_frac, s.overexposed_warn, s.overexposed_fail, message
        )
    if dark == _PASS:
        message = f"Plate brightness is fine ({plate.mean_v:.2f})."
    else:
        message = (
            f"Plate is too dark (brightness {plate.mean_v:.2f}; "
            f"{s.dark_warn:.2f} or more reads well)."
        )
    return _result(code, dark, plate.mean_v, s.dark_warn, s.dark_fail, message)


def check_plate(plate: PlateAnalysis, s: RecognitionSettings) -> list[QualityCheckResult]:
    width = _low_is_worse(plate.width_px, s.plate_width_warn_px, s.plate_width_fail_px)
    width_message = (
        f"Plate is {plate.width_px:.0f} px wide."
        if width == _PASS
        else f"Plate is {plate.width_px:.0f} px wide; "
        f"at least {s.plate_width_warn_px:.0f} px reads reliably."
    )
    sharp = _low_is_worse(plate.sharpness, s.sharpness_warn, s.sharpness_fail)
    sharp_message = (
        f"Plate is sharp (sharpness {plate.sharpness:.0f})."
        if sharp == _PASS
        else f"Plate looks blurred (sharpness {plate.sharpness:.0f}; "
        f"{s.sharpness_warn:.0f} or more is sharp)."
    )
    checks = [
        _result(
            QualityCheck.PLATE_WIDTH_PX,
            width,
            plate.width_px,
            s.plate_width_warn_px,
            s.plate_width_fail_px,
            width_message,
        ),
        _result(
            QualityCheck.PLATE_SHARPNESS,
            sharp,
            plate.sharpness,
            s.sharpness_warn,
            s.sharpness_fail,
            sharp_message,
        ),
        _brightness(plate, s),
    ]
    if plate.tilt_deg is not None:
        tilt = abs(plate.tilt_deg)
        two_lines = plate.line_type is not None and plate.line_type.value == "double"
        fail_deg = s.tilt_fail_deg_double if two_lines else s.tilt_fail_deg
        status = _high_is_worse(tilt, s.tilt_warn_deg, fail_deg)
        message = (
            f"Plate rows are level ({tilt:.0f}°)."
            if status == _PASS
            else f"Plate rows are tilted {tilt:.0f}°; up to {s.tilt_warn_deg:.0f}° reads reliably."
        )
        checks.append(
            _result(QualityCheck.PLATE_TILT_DEG, status, tilt, s.tilt_warn_deg, fail_deg, message)
        )
    return checks


def check_vehicle(v: VehicleAnalysis, s: RecognitionSettings) -> list[QualityCheckResult]:
    truncated = QualityCheckResult(
        code=QualityCheck.VEHICLE_TRUNCATED,
        status=_WARN if v.truncated else _PASS,
        value=1.0 if v.truncated else 0.0,
        threshold=None,
        message=(
            "The vehicle is cut off by the image edge."
            if v.truncated
            else "The whole vehicle is in the picture."
        ),
    )
    frac = v.area_frac
    if frac < s.area_frac_warn:
        status = _FAIL if frac < s.area_frac_fail else _WARN
        message = (
            f"The vehicle fills {frac:.0%} of the image; "
            f"{s.area_frac_warn:.0%} or more is reliable."
        )
        area = _result(
            QualityCheck.VEHICLE_AREA_FRAC,
            status,
            frac,
            s.area_frac_warn,
            s.area_frac_fail,
            message,
        )
    elif frac > s.closeup_frac:
        message = (
            f"The vehicle fills {frac:.0%} of the image; colour is less reliable on close-ups."
        )
        area = QualityCheckResult(
            code=QualityCheck.VEHICLE_AREA_FRAC,
            status=_WARN,
            value=frac,
            threshold=s.closeup_frac,
            message=message,
        )
    else:
        area = QualityCheckResult(
            code=QualityCheck.VEHICLE_AREA_FRAC,
            status=_PASS,
            value=frac,
            threshold=s.area_frac_warn,
            message=f"The vehicle fills {frac:.0%} of the image.",
        )
    return [truncated, area]


def check_image(width: int, height: int, s: RecognitionSettings) -> list[QualityCheckResult]:
    short = min(width, height)
    status = _low_is_worse(short, s.short_side_warn_px, s.short_side_fail_px)
    message = (
        f"The image is {short:.0f} px on its short side."
        if status == _PASS
        else f"The image is {short:.0f} px on its short side; "
        f"{s.short_side_warn_px:.0f} px or more is reliable."
    )
    return [
        _result(
            QualityCheck.IMAGE_SHORT_SIDE_PX,
            status,
            short,
            s.short_side_warn_px,
            s.short_side_fail_px,
            message,
        )
    ]


# --- Levels and readability ---------------------------------------------------------------


def plate_readable(
    plate: PlateAnalysis | None, checks: list[QualityCheckResult], s: RecognitionSettings
) -> bool:
    """Spec 6.3: a plate with a valid grammar, read at or above ``plate_read``, no failed check."""
    if plate is None or not is_valid_plate(plate.norm):
        return False
    return plate.conf >= s.plate_read and all(c.status != _FAIL for c in checks)

def plate_issues_from(
    plate: PlateAnalysis | None, checks: list[QualityCheckResult], s: RecognitionSettings
) -> list[PlateIssue]:
    """Why a plate could not be read (plan 4d decision 3), in enum order with no duplicates.

    Width, sharpness and tilt come from their failed checks. Dark and overexposed read the raw
    values, because the merged brightness check reports only the worse side.
    """
    if plate is None:
        return [PlateIssue.NO_PLATE]
    failed = {c.code for c in _failed(checks)}
    flags = (
        (PlateIssue.PLATE_TOO_SMALL, QualityCheck.PLATE_WIDTH_PX in failed),
        (PlateIssue.PLATE_BLURRY, QualityCheck.PLATE_SHARPNESS in failed),
        (PlateIssue.PLATE_TOO_DARK, plate.mean_v < s.dark_fail),
        (PlateIssue.PLATE_OVEREXPOSED, plate.clipped_frac > s.overexposed_fail),
        (PlateIssue.PLATE_TILTED, QualityCheck.PLATE_TILT_DEG in failed),
    )
    return [issue for issue, hit in flags if hit]


def event_readable(
    plate_norm: str | None,
    plate_conf: float | None,
    issues: list[PlateIssue] | None,
    s: RecognitionSettings,
) -> bool:
    """A gate event's plate is readable: valid grammar, no issue, and a confidence at or above
    ``plate_read``. A node that sends no confidence is not penalised (plan 4d decision 2)."""
    if not is_valid_plate(plate_norm) or issues:
        return False
    return plate_conf is None or plate_conf >= s.plate_read


def entry_facts(ps: "ParkingSession", s: RecognitionSettings) -> EntryFacts:
    """The entry side of the exit decision, from what the session stored.

    A session opened before plan 4d has no plate_in_readable (migration 0007 left it NULL):
    its plate is judged by spec 6.3's rule on what it did store, so a vehicle parked across
    the upgrade is held only for a weak read, not for the upgrade.
    """
    readable = ps.plate_in_readable
    if readable is None:
        readable = event_readable(ps.plate_in, ps.plate_in_conf, None, s)
    return EntryFacts(
        plate=ps.plate_in,
        readable=readable,
        source=ps.plate_in_source,
        card_kind=ps.card_kind,
        tag_plate=ps.tag_plate,
    )


def field_level(
    conf: float | None,
    read: float,
    high: float,
    failed: list[QualityCheckResult],
    invalid_reason: str | None = None,
    cap_reason: str | None = None,
) -> tuple[ConfidenceLevel, list[str]]:
    reasons = [c.message for c in failed]
    for extra in (invalid_reason, cap_reason):
        if extra:
            reasons.append(extra)
    if conf is None or conf < read or invalid_reason or failed:
        level = ConfidenceLevel.LOW
    elif conf >= high and not cap_reason:
        level = ConfidenceLevel.HIGH
    else:
        level = ConfidenceLevel.MEDIUM
    # The confidence sentence names the line the confidence fell short of for this level.
    if conf is not None:
        if level == ConfidenceLevel.LOW and conf < read:
            reasons.append(f"Confidence {conf:.2f} is below {read:.2f}.")
        elif level == ConfidenceLevel.MEDIUM and conf < high:
            reasons.append(f"Confidence {conf:.2f} is below {high:.2f}.")
    return level, reasons


def main_plate(plates: list[PlateAnalysis]) -> tuple[int, PlateAnalysis] | None:
    """The plate with the highest ``det_conf`` and its index; the one judged and summarised."""
    if not plates:
        return None
    index = max(range(len(plates)), key=lambda i: plates[i].det_conf)
    return index, plates[index]


def main_subjects(analysis: AnalyzeResult) -> Subjects:
    """The main vehicle (the recognizer lists the largest first) and its main plate, or
    the main standalone plate when no vehicle was found. At a gate the lane chooses instead:
    see ``gate_subject``."""
    vehicle = analysis.vehicles[0] if analysis.vehicles else None
    found = main_plate(vehicle.plates if vehicle else analysis.standalone_plates)
    return vehicle, found[1] if found else None


def _failed(checks: list[QualityCheckResult]) -> list[QualityCheckResult]:
    return [c for c in checks if c.status == _FAIL]


def _field(
    field: RecognitionField,
    value: str | None,
    conf: float | None,
    read: float,
    high: float,
    failed: list[QualityCheckResult],
    invalid_reason: str | None = None,
    cap_reason: str | None = None,
) -> FieldResult:
    level, reasons = field_level(conf, read, high, failed, invalid_reason, cap_reason)
    return FieldResult(field=field, value=value, conf=conf, level=level, reasons=reasons)


def _plate_field(
    plate: PlateAnalysis | None, checks: list[QualityCheckResult], s: RecognitionSettings
) -> FieldResult:
    if plate is None:
        return _field(
            RecognitionField.PLATE, None, None, s.plate_read, s.plate_high, [], NO_PLATE_REASON
        )
    invalid = None if is_valid_plate(plate.norm) else BAD_GRAMMAR_REASON
    return _field(
        RecognitionField.PLATE,
        plate.display,
        plate.conf,
        s.plate_read,
        s.plate_high,
        _failed(checks),
        invalid,
    )


def plate_field(plate: PlateAnalysis | None, s: RecognitionSettings) -> FieldResult:
    """The plate field of this plate, judged by its own checks."""
    return _plate_field(plate, check_plate(plate, s) if plate else [], s)


def _plate_judgement(
    index: int, plate: PlateAnalysis, checks: list[QualityCheckResult], s: RecognitionSettings
) -> PlateJudgement:
    return PlateJudgement(index=index, checks=checks, readable=plate_readable(plate, checks, s))


def _judge_vehicle(
    index: int, v: VehicleAnalysis, image_checks: list[QualityCheckResult], s: RecognitionSettings
) -> VehicleJudgement:
    checks = check_vehicle(v, s)
    # Vehicle and image failures weigh on every vehicle field; plate failures only on the plate.
    failed = _failed(checks) + _failed(image_checks)
    fields = [
        _field(
            RecognitionField.VEHICLE_CLASS,
            v.vehicle_class.value,
            v.det_conf,
            s.class_read,
            s.class_high,
            failed,
        )
    ]
    if v.vehicle_class == VehicleClass.CAR:
        other = v.vehicle_type == VehicleType.OTHER
        fields.append(
            _field(
                RecognitionField.VEHICLE_TYPE,
                v.vehicle_type.value if v.vehicle_type else None,
                v.type_conf,
                s.type_read,
                s.type_high,
                failed,
                invalid_reason=OTHER_BODY_TYPE_REASON if other else None,
            )
        )
    cap = None
    if v.vehicle_class == VehicleClass.MOTORBIKE:
        cap = MOTORBIKE_COLOUR_CAP
    elif v.area_frac > s.closeup_frac:
        cap = CLOSE_UP_COLOUR_CAP
    fields.append(
        _field(
            RecognitionField.COLOR,
            v.color.value,
            v.color_conf,
            s.color_read,
            s.color_high,
            failed,
            cap_reason=cap,
        )
    )
    main = main_plate(v.plates)
    plate_checks: list[QualityCheckResult] = []
    plate_judgement = None
    if main is not None:
        plate_checks = check_plate(main[1], s)
        plate_judgement = _plate_judgement(main[0], main[1], plate_checks, s)
    fields.append(_plate_field(main[1] if main else None, plate_checks, s))
    return VehicleJudgement(index=index, checks=checks, plate=plate_judgement, fields=fields)


def judge(
    analysis: AnalyzeResult, s: RecognitionSettings
) -> tuple[list[QualityCheckResult], list[VehicleJudgement], list[StandalonePlateJudgement]]:
    image_checks = check_image(analysis.image_width, analysis.image_height, s)
    vehicles = [_judge_vehicle(i, v, image_checks, s) for i, v in enumerate(analysis.vehicles)]
    standalone: list[StandalonePlateJudgement] = []
    main = main_plate(analysis.standalone_plates)
    if main is not None:
        index, plate = main
        checks = check_plate(plate, s)
        standalone.append(
            StandalonePlateJudgement(
                plate=_plate_judgement(index, plate, checks, s),
                field=_plate_field(plate, checks, s),
            )
        )
    return image_checks, vehicles, standalone


# --- Statistics helpers ---------------------------------------------------------------------


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """The Wilson score interval for k successes in n trials; ``None`` with no trials."""
    if n == 0:
        return None
    p = k / n
    z2 = z * z
    denom = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def bucket_of(conf: float) -> tuple[float, float]:
    for low, high in BUCKETS[:-1]:
        if conf < high:
            return low, high
    return BUCKETS[-1]


def _levenshtein(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def char_accuracy(pred: str | None, truth: str) -> float:
    if not truth:
        return 1.0 if not pred else 0.0
    return max(0.0, 1 - _levenshtein(pred or "", truth) / len(truth))


# --- Comparison -------------------------------------------------------------------------------


def appearance_verdict(
    similarity: float | None,
    view_a: VehicleView,
    view_b: VehicleView,
    colour_agree: bool | None,
    type_agree: bool | None,
    s: RecognitionSettings,
    *,
    motorbikes: bool = False,
) -> AppearanceVerdict:
    """Spec 6.7, checked in order. Colour and type are None when they are no evidence, for a
    match or against it. ``motorbikes`` turns a low similarity into a warning."""
    if similarity is None:
        return AppearanceVerdict.UNKNOWN
    if colour_agree is False and type_agree is False:
        return AppearanceVerdict.MISMATCH
    unknown = VehicleView.UNKNOWN
    if view_a != unknown and view_b != unknown and view_a != view_b:
        # Embeddings of different views are not comparable: judge on colour and type alone. One
        # of them must agree, or nothing at all speaks for a match.
        if (colour_agree or type_agree) and False not in (colour_agree, type_agree):
            return AppearanceVerdict.MATCH
        return AppearanceVerdict.UNCERTAIN
    if similarity < s.appearance_low:
        return AppearanceVerdict.UNCERTAIN if motorbikes else AppearanceVerdict.MISMATCH
    if similarity >= s.appearance_high and colour_agree is not False:
        return AppearanceVerdict.MATCH
    return AppearanceVerdict.UNCERTAIN


def cosine(a: list[float] | None, b: list[float] | None) -> float | None:
    if a is None or b is None:
        return None
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    if norm == 0:
        return None
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm


@dataclass(frozen=True)
class VehicleComparison:
    """The verdict on two vehicles, the raw facts behind it and the reasons in words."""

    verdict: AppearanceVerdict
    similarity: float | None = None
    class_agree: bool | None = None
    type_agree: bool | None = None
    color_compatible: bool | None = None
    view_a: VehicleView | None = None
    view_b: VehicleView | None = None
    reasons: tuple[str, ...] = ()


def _class_reasons(a: VehicleClass, b: VehicleClass) -> list[str]:
    """That the classes disagree. Nothing when they agree, which goes without saying."""
    return [] if a == b else [f"One is a {a.value}, the other a {b.value}."]


def _colour_reason(a: ColorName, b: ColorName, compatible: bool, weak: bool = False) -> str:
    colours = f"{a.value}, {b.value}"
    if compatible:
        return f"Colours are compatible ({colours})."
    if weak:
        return f"Colours differ ({colours}), but a read was weak; not counted."
    return f"Colours differ ({colours})."


def _type_reason(a: VehicleType, b: VehicleType, agree: bool, weak: bool = False) -> str:
    if agree:
        return f"Body types agree ({a.value})."
    if weak:
        return f"Body types differ ({a.value}, {b.value}), but a read was weak; not counted."
    return f"Body types differ ({a.value}, {b.value})."


def _weak_type(v: VehicleAnalysis, s: RecognitionSettings) -> bool:
    return v.type_conf is None or v.type_conf < s.type_read or v.vehicle_type == VehicleType.OTHER


def compare_vehicles(
    a: VehicleAnalysis | None,
    embedding_a: list[float] | None,
    b: VehicleAnalysis | None,
    embedding_b: list[float] | None,
    s: RecognitionSettings,
) -> VehicleComparison:
    """Spec 5 section 5.3 with photos on both sides. A weak read that differs is no evidence:
    it is reported, but does not count in the verdict. Nor does a weak body type that agrees;
    colours that are compatible always count. A car against a motorbike is a mismatch whatever
    the rest says (plan 5b decision 2): an honest driver leaves by the lane of the class that
    came in."""
    if a is None or b is None:
        return VehicleComparison(AppearanceVerdict.UNKNOWN, reasons=(NO_VEHICLE_REASON,))

    class_agree = a.vehicle_class == b.vehicle_class
    colour_ok = colours_compatible(a.color, b.color)
    weak_colour = min(a.color_conf, b.color_conf) < s.color_read
    colour_evidence = None if weak_colour and not colour_ok else colour_ok
    reasons = _class_reasons(a.vehicle_class, b.vehicle_class)
    reasons.append(_colour_reason(a.color, b.color, colour_ok, weak_colour))

    type_agree = type_evidence = None
    if a.vehicle_type is not None and b.vehicle_type is not None:
        type_agree = a.vehicle_type == b.vehicle_type
        weak_type = _weak_type(a, s) or _weak_type(b, s)
        type_evidence = None if weak_type else type_agree
        reasons.append(_type_reason(a.vehicle_type, b.vehicle_type, type_agree, weak_type))
    if not class_agree:
        # A car against a motorbike disagrees on type, whatever the reads.
        type_agree = False

    similarity = cosine(embedding_a, embedding_b)
    if similarity is not None:
        if VehicleView.UNKNOWN not in (a.view, b.view) and a.view != b.view:
            reasons.append(f"Views differ ({a.view.value}, {b.view.value}); similarity ignored.")
        elif similarity < s.appearance_low:
            reasons.append(f"Similarity {similarity:.2f} (below {s.appearance_low:.2f}).")
        else:
            reasons.append(f"Similarity {similarity:.2f}.")

    def verdict_for(motorbikes: bool) -> AppearanceVerdict:
        return appearance_verdict(
            similarity,
            a.view,
            b.view,
            colour_evidence,
            type_evidence,
            s,
            motorbikes=motorbikes,
        )

    if class_agree:
        motorbikes = a.vehicle_class == VehicleClass.MOTORBIKE
        verdict = verdict_for(motorbikes and not s.motorbike_similarity_hold)
        if verdict != verdict_for(False):
            reasons.append(MOTORBIKE_SIMILARITY_REASON)
    else:
        verdict = AppearanceVerdict.MISMATCH
    return VehicleComparison(
        verdict,
        similarity,
        class_agree,
        type_agree,
        colour_ok,
        a.view,
        b.view,
        tuple(reasons),
    )


def compare_attributes(
    type_a: VehicleType | None,
    color_a: ColorName | None,
    type_b: VehicleType | None,
    color_b: ColorName | None,
) -> VehicleComparison:
    """Spec 5 section 5.3 with no photo on either side: the types and colours in the events.
    A car type against a motorbike type is a mismatch, as with photos."""
    if (
        type_a is None
        or color_a is None
        or type_b is None
        or color_b is None
        or VehicleType.OTHER in (type_a, type_b)
    ):
        return VehicleComparison(AppearanceVerdict.UNKNOWN, reasons=(MISSING_ATTRIBUTE_REASON,))
    colour_ok = colours_compatible(color_a, color_b)
    type_agree = type_a == type_b
    # The classes the types belong to: a card may leave by the other class's lane.
    class_a, class_b = VEHICLE_TYPE_CLASS[type_a], VEHICLE_TYPE_CLASS[type_b]
    if class_a != class_b or not (colour_ok or type_agree):
        verdict = AppearanceVerdict.MISMATCH
    elif colour_ok and type_agree:
        verdict = AppearanceVerdict.MATCH
    else:
        verdict = AppearanceVerdict.UNCERTAIN
    return VehicleComparison(
        verdict,
        type_agree=type_agree,
        color_compatible=colour_ok,
        reasons=(
            *_class_reasons(class_a, class_b),
            _colour_reason(color_a, color_b, colour_ok),
            _type_reason(type_a, type_b, type_agree),
        ),
    )


def compare_results(
    id_a: int,
    a: AnalyzeResult,
    embedding_a: list[float] | None,
    id_b: int,
    b: AnalyzeResult,
    embedding_b: list[float] | None,
    s: RecognitionSettings,
    *,
    subjects_a: Subjects | None = None,
    subjects_b: Subjects | None = None,
) -> CompareOut:
    """Whether two results show the same vehicle, from each side's vehicle and plate:
    ``subjects_a`` and ``subjects_b``, or the main ones where they are left out. The
    embeddings are those vehicles' own."""
    vehicle_a, plate_a = main_subjects(a) if subjects_a is None else subjects_a
    vehicle_b, plate_b = main_subjects(b) if subjects_b is None else subjects_b
    norm_a = plate_a.norm if plate_a else None
    norm_b = plate_b.norm if plate_b else None
    reasons: list[str] = []

    matched = None
    if is_valid_plate(norm_a) and is_valid_plate(norm_b):
        matched = plates_match(norm_a, norm_b)
    if matched is None:
        reasons.append("A plate could not be read on one side.")
    elif matched:
        reasons.append(f"Plates match ({format_plate(norm_a) or norm_a}).")
    else:
        shown_a, shown_b = format_plate(norm_a) or norm_a, format_plate(norm_b) or norm_b
        reasons.append(f"Plates differ ({shown_a} vs {shown_b}).")

    vehicles = compare_vehicles(vehicle_a, embedding_a, vehicle_b, embedding_b, s)
    reasons.extend(vehicles.reasons)

    entry = EntryFacts(
        plate=norm_a,
        readable=plate_readable(plate_a, check_plate(plate_a, s) if plate_a else [], s),
        source=PlateSource.OCR if norm_a else None,
        card_kind=CardKind.GUEST,
        tag_plate=None,
    )
    exit_facts = ExitFacts(
        captured=True,
        plate=norm_b,
        readable=plate_readable(plate_b, check_plate(plate_b, s) if plate_b else [], s),
    )
    return CompareOut(
        a=id_a,
        b=id_b,
        plate_a=norm_a,
        plate_b=norm_b,
        plates_match=matched,
        class_agree=vehicles.class_agree,
        type_agree=vehicles.type_agree,
        color_compatible=vehicles.color_compatible,
        similarity=vehicles.similarity,
        view_a=vehicles.view_a,
        view_b=vehicles.view_b,
        appearance=vehicles.verdict,
        exit_outcome=outcome_sentence(exit_decision(entry, exit_facts, vehicles.verdict)),
        reasons=reasons,
    )
