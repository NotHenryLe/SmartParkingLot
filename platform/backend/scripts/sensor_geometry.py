"""Camera rigs and sonar mounts for the lot, derived from its bays - plan 3,
spec docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 3.1.

Doc 04's rules, applied to lot_geometry.py's bays:
  * a motorbike finger is watched by one camera 4.5 m over its aisle centre,
    looking straight down, with the top of the image to the north (+z);
  * each car row by an oblique camera at the parent spec's position (its
    section 3.1);
  * every camera renders 1280 x 720 with a 60 degree vertical field of view;
  * every bay has one sonar 2.4 m up, over the bay's centre along the row, and
    1.0 m (motorbike) or 2.25 m (car) behind its front line, the edge on the aisle.

The Unity simulation's cameras and sensors are generated from this module
(sim/unity/tools/generate_lot_data.py), and push_calibration.py projects the
bays through the same cameras, so the simulated view and the polygons the
platform stores cannot disagree.
"""

import math
from dataclasses import dataclass

from sp_schemas.enums import VehicleClass

from scripts.lot_geometry import (
    CAR_BAY_DEPTH,
    MOTO_AISLE,
    MOTO_BAY_DEPTH,
    ZONES,
    SlotSpec,
    ZoneSpec,
    slots_for,
)

IMAGE_WIDTH = 1280
IMAGE_HEIGHT = 720
VERTICAL_FOV_DEG = 60.0
NADIR_HEIGHT = 4.5
SONAR_HEIGHT = 2.4
#: How far behind the bay's front line its sonar hangs (doc 04 section 4.4).
SONAR_SETBACK = {VehicleClass.MOTORBIKE: 1.0, VehicleClass.CAR: 2.25}
#: The car rows' cameras as (position, look-at), from the parent spec section 3.1.
CAR_CAMERAS = {
    "C1": ((36.0, 5.5, -6.25), (28.5, 0.0, -6.25)),
    "C2": ((32.0, 5.5, -6.25), (39.5, 0.0, -6.25)),
}

Vector = tuple[float, float, float]


@dataclass(frozen=True)
class CameraRig:
    zone_id: int
    node_id: str
    position: Vector
    forward: Vector
    #: The up hint Unity's Quaternion.LookRotation takes. For a nadir camera it
    #: is exactly the image's top edge; for an oblique one it is world up.
    up: Vector


@dataclass(frozen=True)
class SonarMount:
    slot_code: str
    node_id: str
    index: int
    position: Vector


def _sub(a: Vector, b: Vector) -> Vector:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vector, b: Vector) -> Vector:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Vector) -> Vector:
    length = math.sqrt(_dot(a, a))
    return (a[0] / length, a[1] / length, a[2] / length)


def aisle_x(zone: ZoneSpec) -> float:
    """The x of the centre line of the aisle the zone's bays open onto."""
    if zone.accepts is VehicleClass.MOTORBIKE:
        return round(zone.origin[0] + MOTO_BAY_DEPTH + MOTO_AISLE / 2, 3)
    west, east = sorted(z.origin[0] for z in ZONES if z.accepts is VehicleClass.CAR)
    return round((west + CAR_BAY_DEPTH + east) / 2, 3)


def camera_rig(zone: ZoneSpec) -> CameraRig:
    if zone.accepts is VehicleClass.MOTORBIKE:
        position = (aisle_x(zone), NADIR_HEIGHT, zone.origin[1] + 2.5)
        return CameraRig(zone.id, zone.node_id, position, (0.0, -1.0, 0.0), (0.0, 0.0, 1.0))
    position, target = CAR_CAMERAS[zone.map_label]
    forward = _unit(_sub(target, position))
    return CameraRig(zone.id, zone.node_id, position, forward, (0.0, 1.0, 0.0))


def camera_rigs() -> list[CameraRig]:
    return [camera_rig(zone) for zone in ZONES]


def project(rig: CameraRig, point: Vector) -> tuple[float, float] | None:
    """A world point in normalised image coordinates, origin top-left, as Unity's
    camera renders it: right = up x forward, then up = forward x right, as
    Quaternion.LookRotation builds them. None for a point behind the camera."""
    right = _unit(_cross(rig.up, rig.forward))
    up = _cross(rig.forward, right)
    offset = _sub(point, rig.position)
    depth = _dot(offset, rig.forward)
    if depth <= 0:
        return None
    half_height = math.tan(math.radians(VERTICAL_FOV_DEG) / 2)
    half_width = half_height * IMAGE_WIDTH / IMAGE_HEIGHT
    u = (_dot(offset, right) / depth / half_width + 1) / 2
    v = (1 - _dot(offset, up) / depth / half_height) / 2
    return (u, v)


def bay_polygon(rig: CameraRig, slot: SlotSpec) -> list[list[float]] | None:
    """A bay's corners in its camera's image, rounded to 4 places; None when a
    corner is behind the camera or off the frame."""
    points = []
    for x, z in slot.map_polygon:
        projected = project(rig, (x, 0.0, z))
        if projected is None or not all(0.0 <= value <= 1.0 for value in projected):
            return None
        points.append([round(projected[0], 4), round(projected[1], 4)])
    return points


def elevation_deg(rig: CameraRig, point: Vector) -> float:
    """The angle below horizontal from the camera to a point (doc 04 section 3.5)."""
    horizontal = math.hypot(point[0] - rig.position[0], point[2] - rig.position[2])
    return math.degrees(math.atan2(rig.position[1] - point[1], horizontal))


def sonar_mount(zone: ZoneSpec, slot: SlotSpec) -> SonarMount:
    xs = [p[0] for p in slot.map_polygon]
    zs = [p[1] for p in slot.map_polygon]
    front = min(xs, key=lambda edge: abs(edge - aisle_x(zone)))
    inward = -1.0 if front == max(xs) else 1.0
    x = round(front + inward * SONAR_SETBACK[zone.accepts], 3)
    return SonarMount(
        slot.code, slot.sonar_node_id, slot.sonar_index,
        (x, SONAR_HEIGHT, round((min(zs) + max(zs)) / 2, 3)),
    )


def sonar_mounts() -> list[SonarMount]:
    return [sonar_mount(zone, slot) for zone in ZONES for slot in slots_for(zone)]
