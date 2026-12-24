"""Judging a recognizer result - plan 4c, spec section 6. Every function is pure."""

import subprocess
import sys
from pathlib import Path

import pytest
from sp_schemas import (
    AppearanceVerdict,
    CheckStatus,
    ColorName,
    ConfidenceLevel,
    PlateBgClass,
    PlateIssue,
    PlateLineType,
    QualityCheck,
    RecognitionField,
    VehicleClass,
    VehicleType,
    VehicleView,
)
from sp_schemas.recognition import (
    AnalyzeResult,
    PlateAnalysis,
    QualityCheckResult,
    RecognitionSettings,
    VehicleAnalysis,
)

from app.services.recognition_rules import (
    BUCKETS,
    appearance_verdict,
    bucket_of,
    char_accuracy,
    check_image,
    check_plate,
    check_vehicle,
    colours_compatible,
    event_readable,
    field_level,
    judge,
    plate_issues_from,
    plate_readable,
    wilson,
)

BACKEND = Path(__file__).resolve().parents[1]
S = RecognitionSettings()
PASS, WARN, FAIL = CheckStatus.PASS, CheckStatus.WARN, CheckStatus.FAIL
HIGH, MEDIUM, LOW = ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM, ConfidenceLevel.LOW


def plate(**kw) -> PlateAnalysis:
    base = dict(
        box=(0.0, 0.0, 100.0, 50.0),
        det_conf=0.9,
        raw="51K12345",
        norm="51K12345",
        display="51K-123.45",
        line_type=PlateLineType.SINGLE,
        conf=0.9,
        valid=True,
        chars=[],
        bg_class=PlateBgClass.WHITE,
        width_px=200.0,
        sharpness=1500.0,
        mean_v=0.6,
        clipped_frac=0.0,
        tilt_deg=0.0,
    )
    base.update(kw)
    return PlateAnalysis(**base)


def vehicle(**kw) -> VehicleAnalysis:
    base = dict(
        box=(0.0, 0.0, 400.0, 300.0),
        det_conf=0.95,
        vehicle_class=VehicleClass.CAR,
        detector_label="car",
        also_truck=False,
        vehicle_type=VehicleType.SEDAN,
        type_conf=0.97,
        type_top3=[],
        color=ColorName.WHITE,
        color_hex="#ffffff",
        color_conf=0.8,
        view=VehicleView.FRONT,
        view_conf=0.9,
        truncated=False,
        area_frac=0.3,
        plates=[plate()],
    )
    base.update(kw)
    return VehicleAnalysis(**base)


def analysis(vehicles=(), standalone=(), w=1280, h=720) -> AnalyzeResult:
    return AnalyzeResult(
        image_width=w,
        image_height=h,
        working_scale=1.0,
        vehicles=list(vehicles),
        standalone_plates=list(standalone),
        models={},
        timings_ms={},
    )


def check(status: CheckStatus, message: str = "m") -> QualityCheckResult:
    return QualityCheckResult(
        code=QualityCheck.PLATE_WIDTH_PX, status=status, value=1.0, threshold=1.0, message=message
    )


def by_code(checks, code):
    return next(c for c in checks if c.code == code)


# --- Plate checks -------------------------------------------------------------


@pytest.mark.parametrize(
    "width, status", [(120, PASS), (100, PASS), (80, WARN), (60, WARN), (50, FAIL)]
)
def test_plate_width_check(width, status):
    c = by_code(check_plate(plate(width_px=width), S), QualityCheck.PLATE_WIDTH_PX)
    assert c.status == status
    assert c.value == width


def test_plate_checks_order_and_tilt_is_optional():
    codes = [c.code for c in check_plate(plate(), S)]
    assert codes == [
        QualityCheck.PLATE_WIDTH_PX,
        QualityCheck.PLATE_SHARPNESS,
        QualityCheck.PLATE_BRIGHTNESS,
        QualityCheck.PLATE_TILT_DEG,
    ]
    assert QualityCheck.PLATE_TILT_DEG not in [c.code for c in check_plate(plate(tilt_deg=None), S)]


@pytest.mark.parametrize(
    "sharp, status", [(1500, PASS), (750, PASS), (500, WARN), (300, WARN), (299, FAIL)]
)
def test_plate_sharpness_check(sharp, status):
    c = by_code(check_plate(plate(sharpness=sharp), S), QualityCheck.PLATE_SHARPNESS)
    assert c.status == status


@pytest.mark.parametrize(
    "line, tilt, status",
    [
        (PlateLineType.SINGLE, 17, WARN),
        (PlateLineType.DOUBLE, 17, FAIL),
        (PlateLineType.SINGLE, -17, WARN),
        (PlateLineType.SINGLE, 25, FAIL),
        (PlateLineType.SINGLE, 5, PASS),
        (PlateLineType.SINGLE, -10, PASS),
        (PlateLineType.DOUBLE, 12, WARN),
    ],
)
def test_tilt_fails_earlier_on_two_lines(line, tilt, status):
    c = by_code(check_plate(plate(line_type=line, tilt_deg=tilt), S), QualityCheck.PLATE_TILT_DEG)
    assert c.status == status


@pytest.mark.parametrize(
    "mean_v, clipped, status, value",
    [
        (0.6, 0.0, PASS, 0.6),
        (0.3, 0.0, WARN, 0.3),
        (0.2, 0.0, FAIL, 0.2),
        (0.6, 0.4, WARN, 0.4),
        (0.6, 0.7, FAIL, 0.7),
        (0.3, 0.7, FAIL, 0.7),  # glare is the worse side
        (0.2, 0.4, FAIL, 0.2),  # darkness is the worse side
        (0.3, 0.4, WARN, 0.3),  # tie: dark wins
    ],
)
def test_brightness_takes_the_worse_side(mean_v, clipped, status, value):
    c = by_code(
        check_plate(plate(mean_v=mean_v, clipped_frac=clipped), S), QualityCheck.PLATE_BRIGHTNESS
    )
    assert c.status == status
    assert c.value == pytest.approx(value)


def test_brightness_messages():
    dark = by_code(check_plate(plate(mean_v=0.3), S), QualityCheck.PLATE_BRIGHTNESS)
    assert dark.message == "Plate is too dark (brightness 0.30; 0.40 or more reads well)."
    glare = by_code(check_plate(plate(clipped_frac=0.5), S), QualityCheck.PLATE_BRIGHTNESS)
    assert glare.message == "50% of the plate is blown out by glare (35% or less reads well)."
    fine = by_code(check_plate(plate(mean_v=0.55), S), QualityCheck.PLATE_BRIGHTNESS)
    assert fine.message == "Plate brightness is fine (0.55)."
    assert fine.status == PASS


def test_plate_messages():
    c = check_plate(plate(width_px=80, sharpness=500, tilt_deg=-12), S)
    assert c[0].message == "Plate is 80 px wide; at least 100 px reads reliably."
    assert c[1].message == "Plate looks blurred (sharpness 500; 750 or more is sharp)."
    assert c[3].message == "Plate rows are tilted 12°; up to 10° reads reliably."
    ok = check_plate(plate(width_px=120, sharpness=1500, tilt_deg=-3), S)
    assert ok[0].message == "Plate is 120 px wide."
    assert ok[1].message == "Plate is sharp (sharpness 1500)."
    assert ok[3].message == "Plate rows are level (3°)."


# --- Vehicle and image checks ---------------------------------------------------


def test_truncated_warns_never_fails():
    t = by_code(check_vehicle(vehicle(truncated=True), S), QualityCheck.VEHICLE_TRUNCATED)
    assert (t.status, t.value) == (WARN, 1.0)
    assert t.message == "The vehicle is cut off by the image edge."
    f = by_code(check_vehicle(vehicle(truncated=False), S), QualityCheck.VEHICLE_TRUNCATED)
    assert (f.status, f.value) == (PASS, 0.0)
    assert f.message == "The whole vehicle is in the picture."


@pytest.mark.parametrize(
    "frac, status, message",
    [
        (0.3, PASS, "The vehicle fills 30% of the image."),
        (0.03, WARN, "The vehicle fills 3% of the image; 5% or more is reliable."),
        (0.005, FAIL, "The vehicle fills 0% of the image; 5% or more is reliable."),
        (0.9, WARN, "The vehicle fills 90% of the image; colour is less reliable on close-ups."),
        (0.85, PASS, "The vehicle fills 85% of the image."),
    ],
)
def test_area_fraction_close_up_warns(frac, status, message):
    c = by_code(check_vehicle(vehicle(area_frac=frac), S), QualityCheck.VEHICLE_AREA_FRAC)
    assert c.status == status
    assert c.message == message


@pytest.mark.parametrize(
    "w, h, status, message",
    [
        (1280, 720, PASS, "The image is 720 px on its short side."),
        (640, 400, WARN, "The image is 400 px on its short side; 480 px or more is reliable."),
        (200, 800, FAIL, "The image is 200 px on its short side; 480 px or more is reliable."),
    ],
)
def test_image_short_side(w, h, status, message):
    (c,) = check_image(w, h, S)
    assert c.code == QualityCheck.IMAGE_SHORT_SIDE_PX
    assert (c.status, c.message) == (status, message)


# --- Levels and readability -----------------------------------------------------


@pytest.mark.parametrize(
    "conf, failed, invalid, cap, level, reasons",
    [
        (None, [], None, None, LOW, []),
        (0.60, [], None, None, LOW, ["Confidence 0.60 is below 0.70."]),
        (0.70, [], None, None, MEDIUM, ["Confidence 0.70 is below 0.85."]),
        (0.84, [], None, None, MEDIUM, ["Confidence 0.84 is below 0.85."]),
        (0.85, [], None, None, HIGH, []),
        (0.99, [check(FAIL, "bad")], None, None, LOW, ["bad"]),
        (0.75, [check(FAIL, "bad")], None, None, LOW, ["bad"]),
        (0.99, [], "invalid", None, LOW, ["invalid"]),
        (0.99, [], None, "capped", MEDIUM, ["capped"]),
        (0.75, [], None, "capped", MEDIUM, ["capped", "Confidence 0.75 is below 0.85."]),
        (0.50, [], None, "capped", LOW, ["capped", "Confidence 0.50 is below 0.70."]),
    ],
)
def test_field_level_rows(conf, failed, invalid, cap, level, reasons):
    got_level, got_reasons = field_level(conf, 0.70, 0.85, failed, invalid, cap)
    assert got_level == level
    assert got_reasons == reasons


def test_plate_readable_rows():
    ok = check(PASS)
    rows = [
        (plate(conf=0.71), [ok], True),
        (plate(conf=0.70), [ok], True),
        (plate(conf=0.69), [ok], False),
        (plate(norm="ABCDEFGH", conf=0.9), [ok], False),
        (plate(norm=None, conf=0.9), [ok], False),
        (plate(conf=0.9), [ok, check(FAIL)], False),
        (plate(conf=0.9), [ok, check(WARN)], True),
        (None, [], False),
    ]
    for p, checks, expected in rows:
        assert plate_readable(p, checks, S) is expected, (p and (p.norm, p.conf), checks)


# --- judge ------------------------------------------------------------------------


def fields(vj):
    return {f.field: f for f in vj.fields}


def test_judge_clean_car():
    image_checks, vehicles, standalone = judge(analysis([vehicle()]), S)
    assert [c.code for c in image_checks] == [QualityCheck.IMAGE_SHORT_SIDE_PX]
    assert standalone == []
    (vj,) = vehicles
    assert vj.index == 0
    assert [f.field for f in vj.fields] == [
        RecognitionField.VEHICLE_CLASS,
        RecognitionField.VEHICLE_TYPE,
        RecognitionField.COLOR,
        RecognitionField.PLATE,
    ]
    f = fields(vj)
    assert f[RecognitionField.VEHICLE_CLASS].value == "car"
    assert f[RecognitionField.VEHICLE_CLASS].conf == 0.95
    assert f[RecognitionField.VEHICLE_TYPE].value == "sedan"
    assert f[RecognitionField.COLOR].value == "white"
    assert f[RecognitionField.PLATE].value == "51K-123.45"
    assert f[RecognitionField.PLATE].conf == 0.9
    assert all(x.level == HIGH for x in vj.fields)
    assert vj.plate is not None and vj.plate.index == 0 and vj.plate.readable


def test_judge_caps_motorbike_colour():
    v = vehicle(
        vehicle_class=VehicleClass.MOTORBIKE, vehicle_type=None, type_conf=None, color_conf=0.9
    )
    _, (vj,), _ = judge(analysis([v]), S)
    assert RecognitionField.VEHICLE_TYPE not in fields(vj)
    colour = fields(vj)[RecognitionField.COLOR]
    assert colour.level == MEDIUM
    assert colour.reasons == [
        "Motorbike colour is capped at medium until labelled data calibrates it."
    ]


def test_judge_caps_close_up_colour():
    _, (vj,), _ = judge(analysis([vehicle(area_frac=0.9, color_conf=0.9)]), S)
    colour = fields(vj)[RecognitionField.COLOR]
    assert colour.level == MEDIUM
    assert "The vehicle fills the frame; white balance can grey a close-up." in colour.reasons


def test_judge_other_body_type_is_low():
    v = vehicle(vehicle_type=VehicleType.OTHER, type_conf=0.99)
    _, (vj,), _ = judge(analysis([v]), S)
    t = fields(vj)[RecognitionField.VEHICLE_TYPE]
    assert t.level == LOW
    assert t.value == "other"
    assert t.reasons == ["No body type reached the classifier's threshold."]


def test_judge_missing_plate():
    _, (vj,), _ = judge(analysis([vehicle(plates=[])]), S)
    p = fields(vj)[RecognitionField.PLATE]
    assert (p.value, p.conf, p.level) == (None, None, LOW)
    assert p.reasons == ["No plate found."]
    assert vj.plate is None


def test_judge_invalid_grammar_plate():
    v = vehicle(plates=[plate(norm="ABCDEFGH", display="ABCDEFGH", conf=0.95)])
    _, (vj,), _ = judge(analysis([v]), S)
    p = fields(vj)[RecognitionField.PLATE]
    assert p.level == LOW
    assert "Plate does not follow the Vietnamese plate grammar." in p.reasons
    assert vj.plate is not None and not vj.plate.readable


def test_judge_main_plate_is_highest_det_conf():
    weak = plate(det_conf=0.5, display="30A-111.11", norm="30A11111")
    strong = plate(det_conf=0.9)
    _, (vj,), _ = judge(analysis([vehicle(plates=[weak, strong])]), S)
    assert vj.plate is not None and vj.plate.index == 1
    assert fields(vj)[RecognitionField.PLATE].value == "51K-123.45"


def test_judge_failed_plate_check_lowers_the_plate_field():
    v = vehicle(plates=[plate(width_px=40)])
    _, (vj,), _ = judge(analysis([v]), S)
    p = fields(vj)[RecognitionField.PLATE]
    assert p.level == LOW
    assert "Plate is 40 px wide; at least 100 px reads reliably." in p.reasons
    assert vj.plate is not None and not vj.plate.readable


def test_judge_image_failure_lowers_vehicle_fields():
    _, (vj,), _ = judge(analysis([vehicle()], w=200, h=150), S)
    assert fields(vj)[RecognitionField.VEHICLE_CLASS].level == LOW


def test_judge_standalone_plate():
    weak = plate(det_conf=0.4)
    strong = plate(det_conf=0.8, display="30A-111.11", norm="30A11111")
    _, vehicles, standalone = judge(analysis(standalone=[weak, strong]), S)
    assert vehicles == []
    (sj,) = standalone
    assert sj.plate.index == 1
    assert sj.field.field == RecognitionField.PLATE
    assert sj.field.value == "30A-111.11"


def test_judge_empty_analysis():
    image_checks, vehicles, standalone = judge(analysis(), S)
    assert [c.code for c in image_checks] == [QualityCheck.IMAGE_SHORT_SIDE_PX]
    assert vehicles == [] and standalone == []


# --- Statistics helpers ---------------------------------------------------------------


def test_wilson_known_values():
    lo, hi = wilson(157, 165)
    assert (round(lo, 3), round(hi, 3)) == (0.907, 0.975)
    assert wilson(0, 0) is None
    assert wilson(20, 20)[1] == pytest.approx(1.0)
    assert wilson(0, 20)[0] == pytest.approx(0.0)


def test_bucket_edges():
    assert bucket_of(0.5) == (0.5, 0.7)
    assert bucket_of(1.0) == (0.95, 1.0)
    assert bucket_of(0.0) == (0.0, 0.5)
    assert bucket_of(0.4999) == (0.0, 0.5)
    assert bucket_of(0.95) == (0.95, 1.0)
    assert len(BUCKETS) == 5


@pytest.mark.parametrize(
    "pred, truth, expected",
    [
        ("51K12345", "51K12345", 1.0),
        (None, "51K12345", 0.0),
        ("51K1234", "51K12345", 0.875),
        ("", "51K12345", 0.0),
        ("51K12346", "51K12345", 0.875),
        ("ZZZZZZZZZZZZ", "51K12345", 0.0),
    ],
)
def test_char_accuracy(pred, truth, expected):
    assert char_accuracy(pred, truth) == pytest.approx(expected)


C = ColorName


@pytest.mark.parametrize(
    "a, b, expected",
    [
        (C.WHITE, C.WHITE, True),
        (C.WHITE, C.SILVER, True),
        (C.SILVER, C.WHITE, True),
        (C.SILVER, C.GREY, True),
        (C.GREY, C.BLACK, True),
        (C.BLACK, C.GREY, True),
        (C.WHITE, C.GREY, False),
        (C.WHITE, C.BLACK, False),
        (C.SILVER, C.BLACK, False),
        (C.RED, C.BLUE, False),
    ],
)
def test_colours_compatible_rows(a, b, expected):
    assert colours_compatible(a, b) is expected


V = VehicleView
A = AppearanceVerdict


@pytest.mark.parametrize(
    "sim, va, vb, colour_agree, type_agree, expected",
    [
        (None, V.FRONT, V.FRONT, True, True, A.UNKNOWN),
        (0.95, V.FRONT, V.FRONT, False, False, A.MISMATCH),
        (0.95, V.FRONT, V.REAR, True, True, A.MATCH),
        (0.95, V.FRONT, V.REAR, True, None, A.MATCH),
        (0.10, V.FRONT, V.REAR, True, True, A.MATCH),
        (0.95, V.FRONT, V.REAR, True, False, A.UNCERTAIN),
        (0.95, V.FRONT, V.SIDE, False, True, A.UNCERTAIN),
        (0.95, V.FRONT, V.SIDE, False, None, A.UNCERTAIN),
        (0.95, V.FRONT, V.REAR, None, True, A.MATCH),
        (0.95, V.FRONT, V.REAR, None, None, A.UNCERTAIN),
        (0.95, V.FRONT, V.REAR, None, False, A.UNCERTAIN),
        (0.65, V.FRONT, V.FRONT, True, True, A.MISMATCH),
        (0.65, V.UNKNOWN, V.REAR, True, True, A.MISMATCH),
        (0.90, V.FRONT, V.FRONT, True, True, A.MATCH),
        (0.95, V.FRONT, V.FRONT, False, True, A.UNCERTAIN),
        (0.95, V.FRONT, V.FRONT, None, None, A.MATCH),
        (0.80, V.FRONT, V.FRONT, True, True, A.UNCERTAIN),
        (0.70, V.FRONT, V.FRONT, True, True, A.UNCERTAIN),
        (0.95, V.UNKNOWN, V.UNKNOWN, True, False, A.MATCH),
        (0.95, V.UNKNOWN, V.REAR, True, True, A.MATCH),
    ],
)
def test_appearance_verdict_rows(sim, va, vb, colour_agree, type_agree, expected):
    assert appearance_verdict(sim, va, vb, colour_agree, type_agree, S) == expected


# --- Plate issues and event readability (plan 4d) -------------------------------


def test_plate_issues_from_rows():
    issue = PlateIssue
    assert plate_issues_from(None, [], S) == [issue.NO_PLATE]
    good = plate()
    assert plate_issues_from(good, check_plate(good, S), S) == []
    for kw, expected in (
        (dict(width_px=10.0), [issue.PLATE_TOO_SMALL]),
        (dict(sharpness=10.0), [issue.PLATE_BLURRY]),
        (dict(tilt_deg=40.0), [issue.PLATE_TILTED]),
        (
            dict(width_px=10.0, sharpness=10.0, tilt_deg=40.0),
            [issue.PLATE_TOO_SMALL, issue.PLATE_BLURRY, issue.PLATE_TILTED],
        ),
        # The merged brightness check reports only dark on a tie; the raw values give both.
        (dict(mean_v=0.0, clipped_frac=1.0), [issue.PLATE_TOO_DARK, issue.PLATE_OVEREXPOSED]),
    ):
        p = plate(**kw)
        assert plate_issues_from(p, check_plate(p, S), S) == expected, kw
    dark = plate(mean_v=0.0)
    assert plate_issues_from(dark, check_plate(dark, S), S) == [issue.PLATE_TOO_DARK]
    glare = plate(clipped_frac=1.0)
    assert plate_issues_from(glare, check_plate(glare, S), S) == [issue.PLATE_OVEREXPOSED]
    # A warn-level brightness is not an issue.
    warn = plate(mean_v=(S.dark_warn + S.dark_fail) / 2)
    assert plate_issues_from(warn, check_plate(warn, S), S) == []


@pytest.mark.parametrize(
    ("norm", "conf", "issues", "expected"),
    [
        ("51K12345", 0.95, None, True),
        ("51K12345", 0.69, None, False),
        ("51K12345", None, None, True),
        ("51K12345", 0.95, [], True),
        ("NOTAPLATE", 0.95, None, False),
        ("51K12345", 0.95, [PlateIssue.PLATE_BLURRY], False),
        (None, 0.95, None, False),
    ],
)
def test_event_readable_rows(norm, conf, issues, expected):
    assert event_readable(norm, conf, issues, S) is expected


def test_readability_agrees_between_a_recognition_and_its_gate_event():
    """4d deferred minor: an upload judged on the recognition page and the same upload sent to a
    gate agree on readability, for every check at pass, warn, fail and its exact fail threshold."""
    widths = (200.0, 80.0, S.plate_width_fail_px, 40.0)
    sharpness = (1500.0, 500.0, S.sharpness_fail, 100.0)
    darkness = (0.6, 0.3, S.dark_fail, 0.1)
    glare = (0.0, 0.4, S.overexposed_fail, 0.7)
    tilts = (0.0, 12.0, S.tilt_fail_deg_double, S.tilt_fail_deg, 25.0)
    lines = (PlateLineType.SINGLE, PlateLineType.DOUBLE)
    confs = (S.plate_read - 0.01, S.plate_read, 0.99)
    norms = (("59F123456", True), ("59F1234S6", False))
    disagreements = []
    for width in widths:
        for sharp in sharpness:
            for mean_v in darkness:
                for clipped in glare:
                    for tilt in tilts:
                        for line in lines:
                            for conf in confs:
                                for norm, valid in norms:
                                    p = plate(
                                        norm=norm, raw=norm, valid=valid, conf=conf,
                                        line_type=line, width_px=width, sharpness=sharp,
                                        mean_v=mean_v, clipped_frac=clipped, tilt_deg=tilt,
                                    )
                                    checks = check_plate(p, S)
                                    page = plate_readable(p, checks, S)
                                    issues = plate_issues_from(p, checks, S)
                                    gate = event_readable(p.norm, p.conf, issues, S)
                                    if page != gate:
                                        disagreements.append((p, page, gate, issues))
    assert disagreements == []
    assert plate_readable(None, [], S) == event_readable(
        None, None, plate_issues_from(None, [], S), S
    )


# --- plan 5c: the tool in ml/ imports these modules ------------------------------------------


def test_the_rules_need_no_database():
    """ml/ measures with these very functions, in an environment that has no database packages."""
    code = (
        "import sys\n"
        "for name in ('sqlmodel', 'sqlalchemy', 'pydantic_settings', 'fastapi'):\n"
        "    sys.modules[name] = None\n"
        "import app.services.gate_subject, app.services.recognition_rules\n"
        "import app.services.recognition_images, app.services.session_rules\n"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
