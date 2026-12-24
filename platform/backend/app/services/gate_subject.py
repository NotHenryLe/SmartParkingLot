"""Which vehicle and which plate a gate's photo is about - plan 5b.

A gate's picture can hold the next vehicle, a sticker or a bare plate, so the gate's
lane and an optional zone of the picture decide what counts. Pure: no database.
"""

import logging
from dataclasses import dataclass

from sp_schemas import PlateIssue, VehicleClass
from sp_schemas.plate import is_valid_plate
from sp_schemas.recognition import AnalyzeResult, Box, PlateAnalysis

log = logging.getLogger(__name__)

#: x0, y0, x1, y1 as fractions of the picture.
Zone = tuple[float, float, float, float]

#: As ``PLATE_GROW`` in the recognizer's pipeline: half of it on each side of a vehicle's box.
_PLATE_GROW = 0.10


@dataclass(frozen=True)
class GateSubject:
    vehicle: int | None  # index into analysis.vehicles
    plate: int | None  # index into all_plates(analysis)
    #: PLATE_NOT_ON_VEHICLE and SEVERAL_PLATES only, in enum order.
    issues: tuple[PlateIssue, ...] = ()


def capture_zone(config: dict | None) -> Zone | None:
    """The gate's ``capture_zone``, or None (the whole picture) when unset or wrong."""
    value = (config or {}).get("capture_zone")
    if value is None:
        return None
    if (
        isinstance(value, list | tuple)
        and len(value) == 4
        # bool is an int to Python; NaN fails the range test.
        and all(type(v) in (int, float) and 0 <= v <= 1 for v in value)
        and value[0] < value[2]
        and value[1] < value[3]
    ):
        x0, y0, x1, y1 = (float(v) for v in value)
        return x0, y0, x1, y1
    log.warning("ignoring capture_zone %r: want [x0, y0, x1, y1] from 0 to 1", value)
    return None


def all_plates(analysis: AnalyzeResult) -> list[PlateAnalysis]:
    """Each vehicle's plates in order, then those on no vehicle."""
    owned = [p for v in analysis.vehicles for p in v.plates]
    return owned + list(analysis.standalone_plates)


def _in_zone(box: Box, analysis: AnalyzeResult, zone: Zone) -> bool:
    x = (box[0] + box[2]) / 2 / analysis.image_width
    y = (box[1] + box[3]) / 2 / analysis.image_height
    return zone[0] <= x <= zone[2] and zone[1] <= y <= zone[3]


def _holds(vehicle: Box, plate: Box) -> bool:
    """As ``owner_of`` in the recognizer's pipeline, edges included."""
    x1, y1, x2, y2 = vehicle
    dx, dy = (x2 - x1) * _PLATE_GROW / 2, (y2 - y1) * _PLATE_GROW / 2
    return (
        plate[0] >= x1 - dx and plate[1] >= y1 - dy and plate[2] <= x2 + dx and plate[3] <= y2 + dy
    )


def gate_subject(
    analysis: AnalyzeResult, lane_class: VehicleClass | None, zone: Zone | None
) -> GateSubject:
    """The vehicle and plate at this gate; a lane without a class takes any vehicle."""
    # The recognizer lists vehicles by their area times its score, so "the first" is a large one
    # it is sure of: as a rule the nearest.
    in_lane = [
        (i, v)
        for i, v in enumerate(analysis.vehicles)
        if lane_class is None or v.vehicle_class == lane_class
    ]
    plates = all_plates(analysis)
    candidates = [
        (i, p) for i, p in enumerate(plates) if zone is None or _in_zone(p.box, analysis, zone)
    ]
    if not candidates:
        return GateSubject(in_lane[0][0] if in_lane else None, None)

    def vehicle_of(plate: PlateAnalysis) -> int | None:
        return next((i for i, v in in_lane if _holds(v.box, plate.box)), None)

    valid = [(i, p) for i, p in candidates if is_valid_plate(p.norm)]
    # The same number twice is one plate: trucks also carry theirs painted on the body.
    several = len({p.norm for _, p in valid}) > 1
    if several:
        chosen, plate = max(valid, key=lambda c: c[1].width_px)
    else:
        chosen, plate = max(
            valid or candidates,
            key=lambda c: (vehicle_of(c[1]) is not None, c[1].det_conf),
        )
    vehicle = vehicle_of(plate)
    issues = []
    if vehicle is None:
        issues.append(PlateIssue.PLATE_NOT_ON_VEHICLE)
    if several:
        issues.append(PlateIssue.SEVERAL_PLATES)
    return GateSubject(vehicle, chosen, tuple(issues))
