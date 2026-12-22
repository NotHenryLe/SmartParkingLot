"""The bridge's configuration (config.yaml) and its secrets (.env)."""

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: An echo this much nearer than the floor is a vehicle.
VEHICLE_CLEARANCE_MM = 500

#: A polygon coordinate, as a fraction of the photo's width or height.
Fraction = Annotated[float, Field(ge=0, le=1)]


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
    t_free: float = 0.25
    t_occupied: float = 0.45
    #: Mean grey level outside which a photo says nothing.
    min_brightness: float = 20.0
    max_brightness: float = 235.0
    min_sharpness: float = 10.0
    mode: Literal["demo", "saver"] = "demo"
    measure_s: float = 2.0
    report_s: float = 10.0
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1893
    http_port: int = 8090
    #: Photos, references and events.csv; a relative path starts at the working directory.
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


class Secrets(BaseSettings):
    """Read from the environment and from .env in the working directory. A
    validation error names the field and never prints the value."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", hide_input_in_errors=True
    )

    #: What the box sends with every report.
    box_token: str = Field(min_length=16)
    mqtt_password_sonar: str
    mqtt_password_zone: str


def load_config(path: Path) -> BridgeConfig:
    return BridgeConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
