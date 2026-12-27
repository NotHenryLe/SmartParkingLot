"""The bridge's configuration (config.yaml) and its secrets (.env, box-tokens.yaml)."""

import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sp_schemas.enums import VehicleClass

from .turns import MIN_PERIOD_S, turn_of

#: An echo this much nearer than the floor is a vehicle.
VEHICLE_CLEARANCE_MM = 500

#: Silence this long, by the box's mode, means it is lost. A configured period
#: must leave room for one missed report within it.
SILENCE_LIMIT_S = {"demo": 10, "saver": 25}
#: A box that is heard but has sent no photo for this long, by its mode, has a
#: camera that no longer vouches for anything. A saver box sends one at least every
#: 10 minutes, so this is two missed photos and a margin.
PHOTO_LIMIT_S = {"demo": 30, "saver": 1260}

#: Beside config.yaml, and not in git.
TOKENS_FILE = "box-tokens.yaml"

#: A polygon coordinate, as a fraction of the photo's width or height.
Fraction = Annotated[float, Field(ge=0, le=1)]
#: The bay in the photo, corner by corner.
Polygon = Annotated[list[tuple[Fraction, Fraction]], Field(min_length=3)]
#: From the sensor down to the floor.
Height = Annotated[int, Field(ge=2000, le=4000)]
#: Its place under the sonar login: 0-4 in one row, 5-9 in the one that faces it.
SensorIndex = Annotated[int, Field(ge=0, le=9)]
#: It names a folder too.
BoxId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")]
#: As in sp_schemas' messages.
BayCode = Annotated[str, Field(min_length=1, max_length=16)]
Login = Annotated[str, Field(min_length=1, max_length=64)]
Mode = Literal["demo", "saver"]
#: Who sends the zone's `source = camera`.
CameraFrom = Literal["bridge", "zone_node"]

#: A TCP port.
Port = Annotated[int, Field(ge=1, le=65535)]


class _Strict(BaseModel):
    """An unknown key is an error, so a typo cannot silently leave a default in place."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class _CameraLimits(_Strict):
    #: A fill ratio up to t_free is an empty bay, from t_occupied a vehicle, and
    #: between them the camera abstains.
    t_free: Fraction = 0.25
    t_occupied: Fraction = 0.45
    #: Mean grey level outside which a photo says nothing.
    min_brightness: float = 20.0
    max_brightness: float = 235.0
    #: Least camera.sharpness() of a usable photo. From synthetic photos only: it
    #: belongs above a real photo through a covered lens and well below one of a real
    #: car. 0 turns the check off.
    min_sharpness: float = 1.5

    @model_validator(mode="after")
    def _limits_are_in_order(self) -> "_CameraLimits":
        if self.t_free >= self.t_occupied:
            raise ValueError("t_free must be below t_occupied")
        if self.min_brightness >= self.max_brightness:
            raise ValueError("min_brightness must be below max_brightness")
        return self


class BoxConfig(_CameraLimits):
    """One box over one bay, with everything the file says about it put together."""

    box_id: BoxId = "box-1"
    slot_code: BayCode = "C1-1"
    zone_id: int = 6
    vehicle_class: VehicleClass = VehicleClass.CAR
    sonar_node_id: Login = "sonar-c1"
    sonar_index: SensorIndex = 0
    zone_node_id: Login = "zone-c-1"
    camera_from: CameraFrom = "bridge"
    height_mm: Height
    polygon: Polygon
    #: Every photo for 30 days, not only those worth another look (store.py).
    keep_all_photos: bool = False
    mode: Mode = "demo"
    #: This box's photos, references and CSV files.
    data_dir: Path

    @property
    def threshold_mm(self) -> int:
        """An echo nearer than this is a vehicle."""
        return self.height_mm - VEHICLE_CLEARANCE_MM

    @property
    def turn(self) -> int:
        """When in the period it measures."""
        return turn_of(self.sonar_index)


class _BoxEntry(_Strict):
    id: BoxId
    bay: BayCode
    sensor_index: SensorIndex
    #: These two replace the zone's and the class's.
    height_mm: Height | None = None
    polygon: Polygon | None = None
    keep_all_photos: bool = False


class _ZoneEntry(_Strict):
    id: int = Field(ge=1)
    vehicle_class: VehicleClass = Field(alias="class")
    height_mm: Height
    #: The logins its boxes are spoken for with.
    sonar_node: Login
    zone_node: Login
    camera_from: CameraFrom = "bridge"
    boxes: list[_BoxEntry] = Field(min_length=1)


def _twice(values: Iterable) -> list:
    return [value for value, number in Counter(values).items() if number > 1]


class BridgeConfig(_CameraLimits):
    """The whole file. The boxes, with their zones' settings filled in, are `boxes`."""

    zones: list[_ZoneEntry] = Field(min_length=1)
    #: Where the bay lies in the photo, for the boxes of a class that do not say.
    polygons: dict[VehicleClass, Polygon] = {}
    mode: Mode = "demo"
    #: The box sleeps this long between measurements and reports; zero would drain it.
    measure_s: float = Field(default=2.0, gt=0)
    report_s: float = Field(default=10.0, gt=0)
    mqtt_host: str = Field(default="127.0.0.1", min_length=1)
    mqtt_port: Port = 1893
    http_port: Port = 8090
    #: A folder per box; load_config resolves a relative path against the config
    #: file's folder.
    data_dir: Path

    @property
    def boxes(self) -> tuple[BoxConfig, ...]:
        limits = {name: getattr(self, name) for name in _CameraLimits.model_fields}
        return tuple(
            BoxConfig(
                box_id=box.id,
                slot_code=box.bay,
                zone_id=zone.id,
                vehicle_class=zone.vehicle_class,
                sonar_node_id=zone.sonar_node,
                sonar_index=box.sensor_index,
                zone_node_id=zone.zone_node,
                camera_from=zone.camera_from,
                height_mm=box.height_mm or zone.height_mm,
                polygon=box.polygon or self.polygons[zone.vehicle_class],
                keep_all_photos=box.keep_all_photos,
                mode=self.mode,
                data_dir=self.data_dir / box.id,
                **limits,
            )
            for zone in self.zones
            for box in zone.boxes
        )

    def box(self, box_id: str | None) -> BoxConfig:
        """The named box, or the only one."""
        boxes = self.boxes
        if box_id is None:
            if len(boxes) > 1:
                raise ValueError(
                    f"the config has {len(boxes)} boxes: say which, such as --box {boxes[0].box_id}"
                )
            return boxes[0]
        for box in boxes:
            if box.box_id == box_id:
                return box
        raise ValueError(f"no box {box_id} in the config")

    @property
    def logins(self) -> tuple[str, ...]:
        """The nodes the bridge speaks for on the broker. A zone node that sends its own
        camera states is not one of them."""
        sonar = [zone.sonar_node for zone in self.zones]
        camera = [zone.zone_node for zone in self.zones if zone.camera_from == "bridge"]
        return tuple(dict.fromkeys(sonar + camera))

    @model_validator(mode="after")
    def _no_two_boxes_are_taken_for_one(self) -> "BridgeConfig":
        pairs = [(zone, box) for zone in self.zones for box in zone.boxes]
        # Windows would put two ids that differ only in case into one folder.
        for what, values in (
            ("zone {} is", [zone.id for zone in self.zones]),
            ("the box id {} is", [box.id.lower() for _, box in pairs]),
            ("the bay {} is", [box.bay for _, box in pairs]),
            ("sensor_index {} is", [f"{box.sensor_index} of {zone.sonar_node}"
                                    for zone, box in pairs]),
        ):  # fmt: skip
            if twice := _twice(values):
                raise ValueError(f"{what.format(twice[0])} there twice")
        return self

    @model_validator(mode="after")
    def _every_bay_is_somewhere_in_its_photo(self) -> "BridgeConfig":
        for zone in self.zones:
            for box in zone.boxes:
                if box.polygon is None and zone.vehicle_class not in self.polygons:
                    raise ValueError(
                        f"{box.id} needs a polygon, or polygons needs one for "
                        f"{zone.vehicle_class.value}"
                    )
        return self

    @model_validator(mode="after")
    def _a_camera_login_has_one_user(self) -> "BridgeConfig":
        """Its heartbeat and its last will speak for every zone it covers, so a bridge and
        a zone node on one login would take each other's zones offline."""
        senders: dict[str, _ZoneEntry] = {}
        for zone in self.zones:
            first = senders.setdefault(zone.zone_node, zone)
            if first.camera_from != zone.camera_from:
                raise ValueError(
                    f"zones {first.id} and {zone.id} share the login {zone.zone_node}, so they "
                    "need the same camera_from"
                )
        return self

    @model_validator(mode="after")
    def _the_period_holds_the_turns(self) -> "BridgeConfig":
        if sum(len(zone.boxes) for zone in self.zones) > 1 and self.measure_s < MIN_PERIOD_S:
            raise ValueError(
                f"measure_s must be at least {MIN_PERIOD_S:g} with more than one box: "
                "neighbours take turns, and six turns do not fit into less"
            )
        return self

    @model_validator(mode="after")
    def _a_missed_report_is_not_a_lost_box(self) -> "BridgeConfig":
        """In the demo mode the box reports every measure_s; in the saver mode up to
        report_s + measure_s apart."""
        if self.mode == "demo":
            period, name, lower = self.measure_s, "measure_s", "measure_s"
        else:
            period = self.report_s + self.measure_s
            name, lower = "(report_s + measure_s)", "report_s or measure_s"
        limit = SILENCE_LIMIT_S[self.mode]
        if 2 * period >= limit:
            raise ValueError(
                f"{self.mode} mode: 2 * {name} must be under the {limit} s silence limit; "
                f"lower {lower}"
            )
        return self


def load_config(path: Path) -> BridgeConfig:
    """A relative data_dir starts at the config file's folder, so the data does not
    move with the directory the bridge is run in."""
    config = BridgeConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    return config.model_copy(update={"data_dir": path.parent / config.data_dir})


class Secrets(BaseSettings):
    """Read from the environment and from .env in the working directory. Neither an error
    nor repr shows a value."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", hide_input_in_errors=True
    )

    #: login:password,login:password,... as in the platform's .env, for the bridge's
    #: logins at least.
    mqtt_users: str = Field(min_length=1, repr=False)

    def passwords(self, logins: Iterable[str]) -> dict[str, str]:
        """The broker would refuse a missing password only at connect time."""
        pairs = (pair.partition(":") for pair in self.mqtt_users.split(","))
        known = {login.strip(): password for login, _, password in pairs}
        found = {}
        for login in logins:
            password = known.get(login, "")
            if not password or password.startswith("CHANGEME"):
                raise ValueError(f"MQTT_USERS has no password for {login}")
            found[login] = password
        return found


#: It is pasted into a C string and sent as a header.
_TOKEN = re.compile(r"[!#-\[\]-~]{16,64}")


def read_tokens(path: Path) -> dict[str, str]:
    """The file as it is, by box. No value goes into an error."""
    try:
        tokens = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (yaml.YAMLError, UnicodeDecodeError):
        raise ValueError(f"{path} is not YAML") from None
    if not isinstance(tokens, dict):
        raise ValueError(f"{path} is not a list of 'box: token' lines")
    owners: dict[str, str] = {}
    for box_id, token in tokens.items():
        if not isinstance(token, str) or not _TOKEN.fullmatch(token):
            raise ValueError(
                f"the token of {box_id} in {path} must be a text of 16 to 64 letters and digits"
            )
        if (owner := owners.setdefault(token, box_id)) != box_id:
            raise ValueError(f"{owner} and {box_id} have the same token in {path}")
    return tokens


def load_tokens(path: Path, box_ids: Iterable[str]) -> dict[str, str]:
    """The token of each of these boxes. A box that is no longer configured opens nothing."""
    tokens = read_tokens(path)
    if missing := [box_id for box_id in box_ids if box_id not in tokens]:
        raise ValueError(
            f"{path} has no token for {missing[0]}"
            + (f" and {len(missing) - 1} more" if len(missing) > 1 else "")
            + ": run python -m tools.tokens"
        )
    return {box_id: tokens[box_id] for box_id in box_ids}
