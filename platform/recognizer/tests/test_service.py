import pytest
from fastapi.testclient import TestClient
from sp_schemas.recognition import AnalyzeResult

from spl_recognizer.pipeline import ImageError, ModelsError
from spl_recognizer.service import MAX_UPLOAD_BYTES, create_app


def _result() -> AnalyzeResult:
    return AnalyzeResult(
        image_width=4,
        image_height=3,
        working_scale=1.0,
        vehicles=[],
        standalone_plates=[],
        models={"detector": "v1"},
        timings_ms={"decode": 1.5},
    )


def _upload(client: TestClient, data: bytes):
    return client.post("/v1/analyze", files={"image": ("car.jpg", data, "image/jpeg")})


def test_analyze_returns_the_result():
    seen = []

    def stub(data: bytes) -> AnalyzeResult:
        seen.append(data)
        return _result()

    with TestClient(create_app(analyze_fn=stub)) as client:
        response = _upload(client, b"abc")
    assert response.status_code == 200
    assert response.json()["image_width"] == 4
    assert response.json()["models"] == {"detector": "v1"}
    assert seen == [b"abc"]


def test_analyze_refuses_more_than_25_mb():
    def stub(data: bytes) -> AnalyzeResult:
        raise AssertionError("an oversized upload must not be analysed")

    with TestClient(create_app(analyze_fn=stub)) as client:
        response = _upload(client, b"x" * (MAX_UPLOAD_BYTES + 1))
    assert response.status_code == 413
    assert response.json()["detail"] == "Image is larger than 25 MB"


def test_analyze_refuses_a_non_image():
    def stub(data: bytes) -> AnalyzeResult:
        raise ImageError("not an image")

    with TestClient(create_app(analyze_fn=stub)) as client:
        response = _upload(client, b"hello")
    assert response.status_code == 422
    assert response.json()["detail"] == "Not a readable JPEG, PNG or WebP image"


def test_health_lists_model_versions():
    with TestClient(create_app(analyze_fn=lambda data: _result())) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "models": {}}


def test_startup_fails_without_models(tmp_path):
    with pytest.raises(ModelsError, match="manifest.json"):
        with TestClient(create_app(models_dir=tmp_path)):
            pass
