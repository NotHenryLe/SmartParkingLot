"""The recognition contract (plan 4c, Task 1)."""

import pytest
from pydantic import ValidationError

from sp_schemas.recognition import (
    AnalyzeResult,
    CharBoxOut,
    PlateAnalysis,
    RecognitionLabelIn,
    RecognitionSettings,
    VehicleAnalysis,
)


def test_label_plate_is_normalised():
    assert RecognitionLabelIn(plate="59h1-609.19").plate == "59H160919"


def test_label_refuses_a_non_plate():
    with pytest.raises(ValidationError, match="Not a plate"):
        RecognitionLabelIn(plate="???")


def test_label_refuses_a_plate_longer_than_12_characters():
    assert RecognitionLabelIn(plate="1" * 12).plate == "1" * 12
    with pytest.raises(ValidationError, match="Not a plate: '1111111111111'"):
        RecognitionLabelIn(plate="1" * 13)


def test_label_refuses_a_type_from_the_other_class():
    with pytest.raises(ValidationError):
        RecognitionLabelIn(vehicle_class="car", vehicle_type="scooter")


def test_label_refuses_a_motorbike_type():
    with pytest.raises(ValidationError):
        RecognitionLabelIn(vehicle_class="motorbike", vehicle_type="scooter")


def test_label_accepts_a_matching_car_type():
    assert RecognitionLabelIn(vehicle_class="car", vehicle_type="sedan").vehicle_type == "sedan"


def test_label_unusable_needs_nothing_else():
    assert RecognitionLabelIn(unusable=True).unusable is True


def test_settings_defaults_match_the_spec():
    s = RecognitionSettings()
    assert (s.plate_read, s.plate_high) == (0.70, 0.85)
    assert (s.class_read, s.class_high) == (0.50, 0.75)
    assert (s.type_read, s.type_high) == (0.85, 0.95)
    assert (s.color_read, s.color_high) == (0.35, 0.60)
    assert (s.plate_width_warn_px, s.plate_width_fail_px) == (100, 60)
    assert (s.sharpness_warn, s.sharpness_fail) == (750, 300)
    assert (s.dark_warn, s.dark_fail) == (0.40, 0.25)
    assert (s.overexposed_warn, s.overexposed_fail) == (0.35, 0.60)
    assert (s.tilt_warn_deg, s.tilt_fail_deg, s.tilt_fail_deg_double) == (10, 20, 15)
    assert (s.area_frac_warn, s.area_frac_fail, s.closeup_frac) == (0.05, 0.01, 0.85)
    assert (s.short_side_warn_px, s.short_side_fail_px) == (480, 240)
    assert (s.appearance_low, s.appearance_high) == (0.70, 0.90)
    assert (s.streak_consecutive, s.streak_window, s.streak_share) == (3, 10, 0.5)


def _refused(**kw):
    with pytest.raises(ValidationError) as e:
        RecognitionSettings(**kw)
    return str(e.value)


def test_settings_refuse_read_above_high():
    msg = _refused(plate_read=0.9, plate_high=0.8)
    assert "plate_read" in msg and "plate_high" in msg


def test_settings_refuse_fail_above_warn_for_width():
    msg = _refused(plate_width_fail_px=120, plate_width_warn_px=100)
    assert "plate_width_fail_px" in msg and "plate_width_warn_px" in msg


def test_settings_refuse_tilt_order():
    msg = _refused(tilt_fail_deg_double=25, tilt_fail_deg=20)
    assert "tilt_fail_deg_double" in msg and "tilt_fail_deg" in msg
    msg = _refused(tilt_warn_deg=16)
    assert "tilt_warn_deg" in msg and "tilt_fail_deg_double" in msg


def test_settings_refuse_other_orders_and_ranges():
    assert "appearance_low" in _refused(appearance_low=0.95)
    assert "overexposed_warn" in _refused(overexposed_warn=0.7)
    assert "streak_consecutive" in _refused(streak_consecutive=11)
    with pytest.raises(ValidationError):
        RecognitionSettings(plate_high=1.5)


def _plate(**kw):
    base = dict(
        box=(1.0, 2.0, 30.0, 12.0), det_conf=0.9, raw="59H1-609.19", norm="59H160919",
        display="59H1-609.19", line_type="single", conf=0.88, valid=True,
        chars=[CharBoxOut(char="5", conf=0.9, box=(0, 0, 4, 8)),
               CharBoxOut(char="9", conf=0.8, box=(5, 0, 9, 8))],
        bg_class="white", width_px=120.0, sharpness=900.0, mean_v=0.5,
        clipped_frac=0.01, tilt_deg=None,
    )
    base.update(kw)
    return PlateAnalysis(**base)


def test_analyze_result_round_trips_json():
    vehicle = VehicleAnalysis(
        box=(0.0, 0.0, 100.0, 80.0), det_conf=0.95, vehicle_class="car",
        detector_label="car", also_truck=False, vehicle_type="sedan", type_conf=0.97,
        type_top3=[{"vehicle_type": "sedan", "p": 0.97}], color="white",
        color_hex="#ffffff", color_conf=0.7, view="front", view_conf=0.8,
        truncated=False, area_frac=0.4, plates=[_plate()],
    )
    result = AnalyzeResult(
        image_width=640, image_height=480, working_scale=1.0, vehicles=[vehicle],
        standalone_plates=[], models={"detector": "v1"}, timings_ms={"total": 12.5},
    )
    again = AnalyzeResult.model_validate_json(result.model_dump_json())
    assert again == result
    assert again.vehicles[0].embedding_b64 is None
    assert len(again.vehicles[0].plates[0].chars) == 2


def test_new_enums_are_exported():
    from sp_schemas import (  # noqa: F401
        AppearanceVerdict,
        CheckStatus,
        ConfidenceLevel,
        QualityCheck,
        RecognitionField,
        VehicleView,
    )
