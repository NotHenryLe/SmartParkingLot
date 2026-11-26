"""The model manifest: the schema, the SHA-256 check and the missing-file report."""
import json

import pytest
from pydantic import ValidationError

from spl_recognizer.manifest import Manifest, ModelEntry, load_manifest, sha256_file, verify


def entry(file: str, sha256: str) -> ModelEntry:
    return ModelEntry(
        file=file, version="1.0.0", sha256=sha256, source="test", licence="MIT",
        input={"shape": [1, 3, 640, 640]}, output="boxes",
    )


def test_verify_accepts_matching_files(tmp_path):
    (tmp_path / "a.onnx").write_bytes(b"model")
    digest = sha256_file(tmp_path / "a.onnx")
    m = Manifest(schema_version=1, models={"char_detector": entry("a.onnx", digest)})
    assert verify(m, tmp_path) == []


def test_verify_names_a_missing_file_and_a_hash_mismatch(tmp_path):
    (tmp_path / "b.onnx").write_bytes(b"changed")
    m = Manifest(schema_version=1, models={
        "char_detector": entry("a.onnx", "0" * 64), "image_encoder": entry("b.onnx", "0" * 64)})
    assert verify(m, tmp_path) == [
        "char_detector: a.onnx is missing", "image_encoder: SHA-256 mismatch for b.onnx"]


def test_an_unknown_role_is_refused(tmp_path):
    with pytest.raises(ValidationError):
        Manifest(schema_version=1, models={"mystery": entry("x.onnx", "0" * 64)})


def test_load_manifest_reads_json_and_checks_the_schema(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"schema_version": 1, "models": {
        "zero_shot_text": entry("t.onnx", "0" * 64).model_dump()}}), encoding="utf-8")
    assert load_manifest(path).models["zero_shot_text"].file == "t.onnx"
    path.write_text(json.dumps({"schema_version": 2, "models": {}}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_manifest(path)
