"""Switch a gate's camera photos on or off, or print the token its camera presents (plan 5b).

    docker compose exec backend python -m scripts.gate_camera on gate-car-in --zone 0 0.2 1 1
    docker compose exec backend python -m scripts.gate_camera off gate-car-in
    docker compose exec backend python -m scripts.gate_camera token gate-car-in

--zone is the part of the picture the vehicle is looked for in: left, top, right and bottom, each
from 0 to 1. Without it, the whole picture, and a zone saved before is removed.
"""

import sys

from sp_schemas.enums import Direction, NodeKind
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Node
from app.services import gate_subject
from app.services.gate_capture import gate_token

USAGE = (
    "usage: python -m scripts.gate_camera "
    "on <gate> [--zone X0 Y0 X1 Y1] | off <gate> | token <gate>"
)


def _refuse(why: str) -> int:
    print(why, file=sys.stderr)
    return 2


def _zone(words: list[str]) -> list[float] | None:
    """The zone as the platform would read it; None for one it would ignore."""
    try:
        values = [float(word) for word in words]
    except ValueError:
        return None
    # Its warning would be a second line beside the refusal.
    was_disabled, gate_subject.log.disabled = gate_subject.log.disabled, True
    try:
        zone = gate_subject.capture_zone({"capture_zone": values})
    finally:
        gate_subject.log.disabled = was_disabled
    return None if zone is None else list(zone)


def _shown(zone: object) -> str:
    """A zone as --zone takes it. A saved one may be anything: the config is free JSON."""
    try:
        return " ".join(f"{value:g}" for value in zone)
    except (TypeError, ValueError):
        return str(zone)


def main(argv: list[str]) -> int:
    match argv:
        case ["on" | "off" | "token" as action, gate_id]:
            zone = None
        case ["on" as action, gate_id, "--zone", x0, y0, x1, y1]:
            zone = _zone([x0, y0, x1, y1])
            if zone is None:
                return _refuse("A zone is X0 Y0 X1 Y1, each from 0 to 1, with X0 < X1 and Y0 < Y1")
        case _:
            return _refuse(USAGE)

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        node = session.get(Node, gate_id)
        if node is None or node.kind is not NodeKind.GATE or node.retired_at is not None:
            return _refuse(f"{gate_id} is not a gate in use")

        token = gate_token(gate_id)
        if token is None and action != "off":
            # Without it the photo route is off, and the MQTT events of a gate that is on are
            # dropped: nothing would be recorded.
            return _refuse("GATE_CAPTURE_SECRET is not set")
        if action == "token":
            print(token)
            return 0

        # A new dict: a change inside the old one would not be saved.
        config = {**(node.config or {}), "sends_images": action == "on"}
        removed = None
        if action == "on":
            # The photo route refuses a gate like this.
            if config.get("direction") not in list(Direction):
                return _refuse(f"{gate_id} has no direction configured")
            if zone is None:
                removed = config.pop("capture_zone", None)
            else:
                config["capture_zone"] = zone
        node.config = config
        session.commit()

    if action == "on":
        print(
            f"{gate_id} now sends photos. Its MQTT gate events are dropped from now on. "
            "Stop the simulation first if it drives this gate."
        )
        where = f"the zone {_shown(zone)} of the photo" if zone else "the whole photo"
        print(f"The vehicle is looked for in {where}.")
        if removed is not None:
            print(
                f"The zone saved before, {_shown(removed)}, was removed, because --zone was not "
                "given."
            )
        print(
            "Both gates of a lane should be on: a vehicle photographed at one side only is not "
            "compared."
        )
    else:
        print(f"{gate_id} no longer sends photos")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
