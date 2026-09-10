#!/usr/bin/env python3
"""Seed the platform's slot polygons from the simulation's camera geometry.

    python sim/unity/tools/push_calibration.py --password <admin password>

Computes where each slot's ground rectangle lands in each virtual camera's
image, and PATCHes those polygons onto the platform. After running it,
/admin/zones shows the real simulated view (via the snapshot server) with
polygons that actually line up with the bays.

Why a Python script rather than having Unity POST them: calibration is an
operator action, not something a camera asserts about itself. The same reasoning
keeps ground truth on the REST API. It also means the polygons can be seeded
before Unity is even installed, so the dashboard is not empty while you set up.

The projection mirrors LotLayout.CameraPose and VirtualCamera.ProjectSlotPolygons
in C#. The two are checked against each other by --compare, which prints both.
"""

import argparse
import json
import math
import sys
import urllib.error
import urllib.request

# ── geometry, mirroring LotLayout.cs ────────────────────────────────────────
SLOTS_PER_ROW = 5
SLOT_WIDTH = 2.5
SLOT_LENGTH = 5.0
AISLE_WIDTH = 6.0
CAMERA_HEIGHT = 5.5
CAMERA_SETBACK = 2.0
VERTICAL_FOV_DEG = 60.0
ASPECT = 1280 / 720


def row_sign(row: int) -> float:
    return 1.0 if row == 0 else -1.0


def slot_center_x(index: int) -> float:
    span = SLOTS_PER_ROW * SLOT_WIDTH
    return -span / 2 + SLOT_WIDTH * (index + 0.5)


def slot_corners(row: int, index: int) -> list[tuple[float, float, float]]:
    sign = row_sign(row)
    x = slot_center_x(index)
    front = sign * (AISLE_WIDTH / 2)
    back = front + sign * SLOT_LENGTH
    half = SLOT_WIDTH / 2
    return [
        (x - half, 0.0, front),
        (x + half, 0.0, front),
        (x + half, 0.0, back),
        (x - half, 0.0, back),
    ]


def camera_pose(row: int):
    sign = row_sign(row)
    position = (0.0, CAMERA_HEIGHT, -sign * CAMERA_SETBACK)
    front = sign * (AISLE_WIDTH / 2)
    target = (0.0, 0.0, front + sign * SLOT_LENGTH / 2)
    return position, target


def look_at_basis(position, target):
    """Right-handed basis with forward = target - position, matching Unity."""
    fx, fy, fz = (t - p for t, p in zip(target, position))
    length = math.sqrt(fx * fx + fy * fy + fz * fz)
    forward = (fx / length, fy / length, fz / length)

    # right = normalize(cross(up, forward)) with up = +y, as Unity does.
    # Expanded by hand so this file needs no vector library:
    #   cross((0,1,0), f) = (1*fz - 0*fy, 0*fx - 0*fz, 0*fy - 1*fx)
    rx, ry, rz = forward[2], 0.0, -forward[0]
    rlen = math.hypot(rx, rz) or 1.0
    right = (rx / rlen, ry, rz / rlen)

    # up = cross(forward, right)
    ux = forward[1] * right[2] - forward[2] * right[1]
    uy = forward[2] * right[0] - forward[0] * right[2]
    uz = forward[0] * right[1] - forward[1] * right[0]
    return right, (ux, uy, uz), forward


def project(point, position, right, up, forward) -> tuple[float, float] | None:
    """World point to normalised image coords, origin top-left."""
    dx, dy, dz = (p - c for p, c in zip(point, position))
    cam_x = dx * right[0] + dy * right[1] + dz * right[2]
    cam_y = dx * up[0] + dy * up[1] + dz * up[2]
    cam_z = dx * forward[0] + dy * forward[1] + dz * forward[2]
    if cam_z <= 0:
        return None  # behind the camera

    half_height = math.tan(math.radians(VERTICAL_FOV_DEG) / 2)
    half_width = half_height * ASPECT

    ndc_x = (cam_x / cam_z) / half_width
    ndc_y = (cam_y / cam_z) / half_height

    # Viewport is [-1,1]; image space is [0,1] with y flipped.
    return (
        round(min(1.0, max(0.0, (ndc_x + 1) / 2)), 4),
        round(min(1.0, max(0.0, (1 - ndc_y) / 2)), 4),
    )


def polygons_for_row(row: int) -> dict[str, list[list[float]]]:
    position, target = camera_pose(row)
    right, up, forward = look_at_basis(position, target)

    result = {}
    for index in range(SLOTS_PER_ROW):
        code = f"{'A' if row == 0 else 'B'}{index + 1}"
        points = []
        for corner in slot_corners(row, index):
            projected = project(corner, position, right, up, forward)
            if projected is None:
                break
            points.append([projected[0], projected[1]])
        if len(points) == 4:
            result[code] = points
    return result


def elevation_to_far_corner(row: int) -> float:
    position, _ = camera_pose(row)
    sign = row_sign(row)
    back = sign * (AISLE_WIDTH / 2) + sign * SLOT_LENGTH
    far = (SLOTS_PER_ROW * SLOT_WIDTH / 2, 0.0, back)
    flat = math.hypot(far[0] - position[0], far[2] - position[2])
    return math.degrees(math.atan2(position[1], flat))


# ── platform API ────────────────────────────────────────────────────────────
def request(url: str, method: str = "GET", body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=10) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--camera-url", default="http://host.docker.internal:8099",
                        help="Snapshot server, as the BACKEND container sees it.")
    parser.add_argument("--compare", action="store_true",
                        help="Print the polygons and the geometry check without writing anything.")
    args = parser.parse_args()

    for row in (0, 1):
        elevation = elevation_to_far_corner(row)
        verdict = ("meets the >=25 deg preference" if elevation >= 25
                   else "clears the >=20 deg rule" if elevation >= 20
                   else "BELOW the >=20 deg rule")
        print(f"row {'A' if row == 0 else 'B'}: camera elevation to the farthest "
              f"slot corner {elevation:.1f} deg — {verdict} (doc 04 §3.5)")

    polygons = {}
    for row in (0, 1):
        polygons.update(polygons_for_row(row))

    if args.compare:
        print(json.dumps(polygons, indent=2))
        return 0

    if not args.password:
        print("error: --password is required to write calibration", file=sys.stderr)
        return 2

    try:
        tokens = request(f"{args.api}/api/v1/auth/login", "POST",
                         {"username": args.username, "password": args.password})
        token = tokens["access_token"]
        slots = request(f"{args.api}/api/v1/slots", token=token)
        zones = request(f"{args.api}/api/v1/zones", token=token)
    except urllib.error.URLError as exc:
        print(f"error: cannot reach the platform at {args.api}: {exc}", file=sys.stderr)
        return 2

    by_code = {slot["code"]: slot for slot in slots}
    written = 0
    for code, polygon in polygons.items():
        slot = by_code.get(code)
        if slot is None:
            print(f"  skipped {code}: no such slot in the platform")
            continue
        request(f"{args.api}/api/v1/slots/{slot['id']}", "PATCH",
                {"polygon": polygon}, token=token)
        written += 1
    print(f"\nwrote {written} polygons; the zone node reloads them from the retained "
          f"config without restarting (FR-5.2)")

    # Point the zones at the simulation's snapshot server so the calibration
    # editor renders the actual view rather than the placeholder.
    for zone in zones:
        url = f"{args.camera_url}/zone/{zone['id']}.jpg"
        request(f"{args.api}/api/v1/zones/{zone['id']}", "PATCH",
                {"camera_url": url}, token=token)
        print(f"  zone {zone['id']} camera_url -> {url}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
