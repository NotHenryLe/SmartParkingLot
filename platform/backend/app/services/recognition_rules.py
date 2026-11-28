"""Judging a recognizer result - plan 4c, spec section 6.

The recognizer measures; this module judges, using ``RecognitionSettings``. Every
function is pure (math only: no database, no FastAPI, no NumPy), so the upload route,
the stats and the comparison all judge the same way.
"""

import math

from sp_schemas import (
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

_COMPATIBLE_COLOURS = (
    frozenset({ColorName.WHITE, ColorName.SILVER}),
    frozenset({ColorName.SILVER, ColorName.GREY}),
    frozenset({ColorName.GREY, ColorName.BLACK}),
)

NO_PLATE_REASON = "No plate found."
BAD_GRAMMAR_REASON = "Plate does not follow the Vietnamese plate grammar."
OTHER_BODY_TYPE_REASON = "No body type reached the classifier's threshold."
MOTORBIKE_COLOUR_CAP = "Motorbike colour is capped at medium until labelled data calibrates it."
CLOSE_UP_COLOUR_CAP = "The vehicle fills the frame; white balance can grey a close-up."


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


def main_subjects(
    analysis: AnalyzeResult,
) -> tuple[VehicleAnalysis | None, PlateAnalysis | None]:
    """The main vehicle (the recognizer lists the largest first) and its main plate, or
    the main standalone plate when no vehicle was found."""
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


def colours_compatible(a: ColorName, b: ColorName) -> bool:
    return a == b or frozenset({a, b}) in _COMPATIBLE_COLOURS


def appearance_verdict(
    similarity: float | None,
    view_a: VehicleView,
    view_b: VehicleView,
    colour_ok: bool,
    type_agree: bool | None,
    s: RecognitionSettings,
) -> AppearanceVerdict:
    """Spec 6.7, checked in order."""
    if similarity is None:
        return AppearanceVerdict.UNKNOWN
    if not colour_ok and type_agree is False:
        return AppearanceVerdict.MISMATCH
    unknown = VehicleView.UNKNOWN
    if view_a != unknown and view_b != unknown and view_a != view_b:
        # Embeddings of different views are not comparable: judge on colour and type alone.
        if colour_ok and type_agree is not False:
            return AppearanceVerdict.MATCH
        return AppearanceVerdict.UNCERTAIN
    if similarity < s.appearance_low:
        return AppearanceVerdict.MISMATCH
    if similarity >= s.appearance_high and colour_ok:
        return AppearanceVerdict.MATCH
    return AppearanceVerdict.UNCERTAIN


def cosine(a: list[float] | None, b: list[float] | None) -> float | None:
    if a is None or b is None:
        return None
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    if norm == 0:
        return None
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm


def compare_results(
    id_a: int,
    a: AnalyzeResult,
    embedding_a: list[float] | None,
    id_b: int,
    b: AnalyzeResult,
    embedding_b: list[float] | None,
    s: RecognitionSettings,
) -> CompareOut:
    """Whether two results show the same vehicle, from each side's main vehicle and plate."""
    vehicle_a, plate_a = main_subjects(a)
    vehicle_b, plate_b = main_subjects(b)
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

    class_agree = type_agree = colour_ok = similarity = None
    view_a = view_b = None
    if vehicle_a is not None and vehicle_b is not None:
        class_agree = vehicle_a.vehicle_class == vehicle_b.vehicle_class
        colour_ok = colours_compatible(vehicle_a.color, vehicle_b.color)
        colours = f"{vehicle_a.color.value}, {vehicle_b.color.value}"
        reasons.append(
            f"Colours are compatible ({colours})." if colour_ok else f"Colours differ ({colours})."
        )
        if vehicle_a.vehicle_type is not None and vehicle_b.vehicle_type is not None:
            type_agree = vehicle_a.vehicle_type == vehicle_b.vehicle_type
            types = f"{vehicle_a.vehicle_type.value}, {vehicle_b.vehicle_type.value}"
            reasons.append(
                f"Body types agree ({vehicle_a.vehicle_type.value})."
                if type_agree
                else f"Body types differ ({types})."
            )
        if class_agree is False:
            # A car against a motorbike disagrees on type even when one side has no body type.
            type_agree = False
        view_a, view_b = vehicle_a.view, vehicle_b.view
        similarity = cosine(embedding_a, embedding_b)
        if similarity is not None:
            views_differ = VehicleView.UNKNOWN not in (view_a, view_b) and view_a != view_b
            reasons.append(
                f"Views differ ({view_a.value}, {view_b.value}); similarity ignored."
                if views_differ
                else f"Similarity {similarity:.2f}."
            )

    appearance = appearance_verdict(
        similarity,
        view_a or VehicleView.UNKNOWN,
        view_b or VehicleView.UNKNOWN,
        bool(colour_ok),
        type_agree,
        s,
    )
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
        class_agree=class_agree,
        type_agree=type_agree,
        color_compatible=colour_ok,
        similarity=similarity,
        view_a=view_a,
        view_b=view_b,
        appearance=appearance,
        exit_outcome=outcome_sentence(exit_decision(entry, exit_facts, appearance)),
        reasons=reasons,
    )
