"""Builders for recognizer results, shared by the recognition tests."""

from sp_schemas import (
    ColorName,
    PlateBgClass,
    PlateLineType,
    VehicleClass,
    VehicleType,
    VehicleView,
)
from sp_schemas.recognition import AnalyzeResult, PlateAnalysis, VehicleAnalysis

MODELS = {"vehicle_detector": "1", "plate_detector": "1", "plate_reader": "1"}


def plate_analysis(**overrides) -> PlateAnalysis:
    base = dict(
        box=(10.0, 10.0, 110.0, 60.0),
        det_conf=0.9,
        raw="51K12345",
        norm="51K12345",
        display="51K-123.45",
        line_type=PlateLineType.SINGLE,
        conf=0.95,
        valid=True,
        chars=[],
        bg_class=PlateBgClass.WHITE,
        width_px=200.0,
        sharpness=1500.0,
        mean_v=0.6,
        clipped_frac=0.0,
        tilt_deg=0.0,
    )
    base.update(overrides)
    return PlateAnalysis(**base)


def vehicle_analysis(**overrides) -> VehicleAnalysis:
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
        plates=[plate_analysis()],
    )
    base.update(overrides)
    return VehicleAnalysis(**base)


def analysis(**overrides) -> AnalyzeResult:
    """A valid car with one valid plate; `overrides` replaces any AnalyzeResult field."""
    base = dict(
        image_width=1280,
        image_height=720,
        working_scale=1.0,
        vehicles=[vehicle_analysis()],
        standalone_plates=[],
        models=MODELS,
        timings_ms={"total": 1.0},
    )
    base.update(overrides)
    return AnalyzeResult(**base)


def empty_analysis() -> AnalyzeResult:
    return analysis(vehicles=[], standalone_plates=[])
