#!/usr/bin/env python3
"""Push the simulation's calibration to the platform - plan 3, spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 5.3.

    python sim/unity/tools/push_calibration.py --compare
    python sim/unity/tools/push_calibration.py --save calibration-backup.json
    python sim/unity/tools/push_calibration.py --restore calibration-backup.json

Projects every bay's corners through its zone's camera - the rigs in
platform/backend/scripts/sensor_geometry.py, which Unity's cameras are generated
from - PATCHes each slot's polygon, and points each zone's camera_url at Unity's
snapshot server, so /admin/zones shows the simulated view with the real polygons
over it. Calibration is an operator action, so it goes through the REST API,
not from Unity.

--save writes the zones' camera_url and the slots' polygons as they are before
pushing, and refuses a file that already exists: it may hold the only copy of
what the first push replaced. --restore puts them back (the live soak, spec
section 9.3). --save, --compare and --restore are alternatives; --save alone
still pushes.

The API and the account come from --api / SPL_API_URL and --username /
SPL_OPERATOR_USERNAME, the password from SPL_OPERATOR_PASSWORD or a prompt. It is
never an argument, so it never lands in shell history.
"""

import argparse
import getpass
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

REPO = pathlib.Path(__file__).resolve().parents[3]
for _path in (REPO / "platform" / "shared" / "sp_schemas", REPO / "platform" / "backend"):
    sys.path.insert(0, str(_path))

from scripts import sensor_geometry  # noqa: E402
from scripts.lot_geometry import ZONES, slots_for  # noqa: E402

#: Unity's snapshot server, as the backend container reaches the host.
DEFAULT_CAMERA_BASE = "http://host.docker.internal:8099"


def polygons() -> dict[str, list[list[float]]]:
    """Every bay's corners in its camera's image, normalised, origin top-left."""
    result = {}
    for zone in ZONES:
        rig = sensor_geometry.camera_rig(zone)
        for slot in slots_for(zone):
            polygon = sensor_geometry.bay_polygon(rig, slot)
            if polygon is None:
                raise ValueError(f"{slot.code} is not wholly inside its camera's image")
            result[slot.code] = polygon
    return result


def camera_url(base: str, zone_id: int) -> str:
    return f"{base.rstrip('/')}/zone/{zone_id}.jpg"


def request(url: str, method: str = "GET", body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=15) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def login(api: str, username: str, password: str) -> str:
    tokens = request(f"{api}/api/v1/auth/login", "POST", {"username": username, "password": password})
    return tokens["access_token"]


def save(api: str, token: str, path: pathlib.Path) -> None:
    if path.exists():
        raise FileExistsError(
            f"{path} exists: it may hold the only copy of the calibration it replaced; "
            "pick another file or move it aside"
        )
    zones = request(f"{api}/api/v1/zones", token=token)
    slots = request(f"{api}/api/v1/slots", token=token)
    saved = {
        "zones": {str(zone["id"]): zone["camera_url"] for zone in zones},
        "slots": {slot["code"]: slot["polygon"] for slot in slots},
    }
    path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    print(f"saved {len(saved['zones'])} camera URLs and {len(saved['slots'])} polygons to {path}")


def push(api: str, token: str, camera_base: str) -> None:
    by_code = {slot["code"]: slot for slot in request(f"{api}/api/v1/slots", token=token)}
    written = 0
    for code, polygon in polygons().items():
        slot = by_code.get(code)
        if slot is None:
            print(f"  skipped {code}: no such slot in the platform")
            continue
        request(f"{api}/api/v1/slots/{slot['id']}", "PATCH", {"polygon": polygon}, token=token)
        written += 1
    print(f"wrote {written} polygons; each zone node gets them in its retained config (FR-5.2)")
    for zone in request(f"{api}/api/v1/zones", token=token):
        url = camera_url(camera_base, zone["id"])
        request(f"{api}/api/v1/zones/{zone['id']}", "PATCH", {"camera_url": url}, token=token)
        print(f"  zone {zone['id']} camera_url -> {url}")


def restore(api: str, token: str, path: pathlib.Path) -> None:
    saved = json.loads(path.read_text(encoding="utf-8"))
    by_code = {slot["code"]: slot for slot in request(f"{api}/api/v1/slots", token=token)}
    for code, polygon in saved["slots"].items():
        if code in by_code:
            request(f"{api}/api/v1/slots/{by_code[code]['id']}", "PATCH", {"polygon": polygon}, token=token)
    for zone_id, url in saved["zones"].items():
        request(f"{api}/api/v1/zones/{zone_id}", "PATCH", {"camera_url": url}, token=token)
    print(f"restored {len(saved['zones'])} camera URLs and {len(saved['slots'])} polygons from {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default=os.environ.get("SPL_API_URL", "http://localhost:8000"))
    parser.add_argument("--username", default=os.environ.get("SPL_OPERATOR_USERNAME", "admin"))
    parser.add_argument("--camera-base", default=DEFAULT_CAMERA_BASE,
                        help="Unity's snapshot server, as the backend container reaches it.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--save", type=pathlib.Path, metavar="FILE",
                       help="Save the current values here first; refuses a file that already exists.")
    modes.add_argument("--compare", action="store_true", help="Print the polygons; write nothing.")
    modes.add_argument("--restore", type=pathlib.Path, metavar="FILE", help="Put back what --save wrote.")
    args = parser.parse_args()

    if args.compare:
        print(json.dumps(polygons(), indent=2))
        return 0
    password = os.environ.get("SPL_OPERATOR_PASSWORD") or getpass.getpass(f"password for {args.username}: ")
    try:
        token = login(args.api, args.username, password)
        if args.restore:
            restore(args.api, token, args.restore)
            return 0
        if args.save:
            save(args.api, token, args.save)
        push(args.api, token, args.camera_base)
    except FileExistsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except urllib.error.HTTPError as exc:
        print(f"error: HTTP {exc.code} from {exc.url}", file=sys.stderr)
        return 2
    except urllib.error.URLError as exc:
        print(f"error: cannot reach the platform at {args.api}: {exc.reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
