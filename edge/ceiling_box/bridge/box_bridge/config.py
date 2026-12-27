"""The bridge's configuration (config.yaml) and its secrets (.env)."""

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: An echo this much nearer than the floor is a vehicle.
VEHICLE_CLEARANCE_MM = 500

#: Silence this long, by the box's mode, means it is lost. A configured period
#: must leave room for one missed report within it.
SILENCE_LIMIT_S = {"demo": 10, "saver": 25}
#: A box that is heard but has sent no photo for this long, by its mode, has a
#: camera that no longer vouches for anything. A saver box sends one at least every
#: 10 minutes, so this is two missed photos and a margin.
PHOTO_LIMIT_S = {"demo": 30, "saver": 1260}

#: A polygon coordinate, as a fraction of the photo's width or height.
Fraction = Annotated[float, Field(ge=0, le=1)]

#: A TCP port.
Port = Annotated[int, Field(ge=1, le=65535)]


class BridgeConfig(BaseModel):
    """One box over one bay. An unknown key is an error, so a typo cannot
    silently leave a default in place."""

    model_config = ConfigDict(extra="forbid")

    box_id: str = "box-1"
    slot_code: str = "C1-1"
    zone_id: int = 6
    sonar_node_id: str = "sonar-c1"
    sonar_index: int = 0
    zone_node_id: str = "zone-c-1"
    #: From the sensor down to the floor.
    height_mm: int = Field(ge=2000, le=4000)
    #: The bay in the photo, corner by corner.
    polygon: list[tuple[Fraction, Fraction]] = Field(min_length=3)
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
    mode: Literal["demo", "saver"] = "demo"
    #: The box sleeps this long between measurements and reports; zero would drain it.
    measure_s: float = Field(default=2.0, gt=0)
    report_s: float = Field(default=10.0, gt=0)
    mqtt_host: str = Field(default="127.0.0.1", min_length=1)
    mqtt_port: Port = 1893
    http_port: Port = 8090
    #: Photos, references and the CSV files; load_config resolves a relative path
    #: against the config file's folder.
    data_dir: Path

    @property
    def threshold_mm(self) -> int:
        """An echo nearer than this is a vehicle."""
        return self.height_mm - VEHICLE_CLEARANCE_MM

    @model_validator(mode="after")
    def _limits_are_in_order(self) -> "BridgeConfig":
        if self.t_free >= self.t_occupied:
            raise ValueError("t_free must be below t_occupied")
        if self.min_brightness >= self.max_brightness:
            raise ValueError("min_brightness must be below max_brightness")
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


class Secrets(BaseSettings):
    """Read from the environment and from .env in the working directory. A
    validation error names the field and never prints the value, and neither
    does repr."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", hide_input_in_errors=True
    )

    #: What the box sends with every report.
    box_token: str = Field(min_length=16, repr=False)
    mqtt_password_sonar: str = Field(min_length=1, repr=False)
    mqtt_password_zone: str = Field(min_length=1, repr=False)

    @field_validator("mqtt_password_sonar", "mqtt_password_zone")
    @classmethod
    def _not_the_placeholder(cls, value: str) -> str:
        """The broker would only refuse it at connect time."""
        if value.startswith("CHANGEME"):
            raise ValueError("replace the CHANGEME placeholder")
        return value


def load_config(path: Path) -> BridgeConfig:
    """A relative data_dir starts at the config file's folder, so the data does not
    move with the directory the bridge is run in."""
    config = BridgeConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    return config.model_copy(update={"data_dir": path.parent / config.data_dir})
