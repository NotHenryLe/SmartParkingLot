"""The model manifest: which model files the recognizer expects, and their SHA-256 hashes.

The recognizer service checks every file against this before it loads anything, so a
missing or altered model is refused instead of silently producing wrong readings.
"""
import hashlib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ModelRole = Literal[
    "vehicle_detector", "plate_detector", "char_detector",
    "image_encoder", "body_type_head", "zero_shot_text",
]

_HEX64 = r"^[0-9a-fA-F]{64}$"


class ModelEntry(BaseModel):
    file: str
    version: str
    sha256: str = Field(pattern=_HEX64)
    source: str
    licence: str
    input: dict[str, Any]
    output: str
    classes: list[str] | None = None

    @field_validator("file")
    @classmethod
    def _plain_file_name(cls, value: str) -> str:
        # The file must sit directly in the models folder, never somewhere else.
        if not value or Path(value).name != value or value in (".", ".."):
            raise ValueError("file must be a plain file name inside the models folder")
        return value


class Manifest(BaseModel):
    schema_version: Literal[1]
    models: dict[ModelRole, ModelEntry]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path) -> Manifest:
    return Manifest.model_validate_json(path.read_text(encoding="utf-8"))


def verify(manifest: Manifest, models_dir: Path) -> list[str]:
    """One plain sentence per problem, in the manifest's role order; empty means all is in place."""
    problems: list[str] = []
    for role, model in manifest.models.items():
        path = models_dir / model.file
        if not path.is_file():
            problems.append(f"{role}: {model.file} is missing")
        elif sha256_file(path) != model.sha256.lower():
            problems.append(f"{role}: SHA-256 mismatch for {model.file}")
    return problems
