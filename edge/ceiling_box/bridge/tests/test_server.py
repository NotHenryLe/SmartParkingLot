"""The HTTP side: who gets in, what is accepted, and what the box is told."""

import logging
import threading

import pytest
from fastapi.testclient import TestClient

from box_bridge.config import BridgeConfig
from box_bridge.pipeline import Reply
from box_bridge.server import MAX_BODY_BYTES, MAX_PHOTO_BYTES, create_app

TOKEN = "a-token-of-thirty-two-characters"
URL = "/box/v1/report"
FIELDS = {
    "box_id": "box-1",
    "seq": "7",
    "mode": "demo",
    "samples_mm": "[2600,null,2598,2601,2599]",
    "battery_mv": "3900",
    "rssi": "-61",
    "uptime_s": "120",
    "fw_version": "box-0.1",
}
PHOTO = {"photo": ("box.jpg", b"\xff\xd8photo\xff\xd9", "image/jpeg")}
REPLY = {
    "mode": "demo",
    "measure_s": 2.0,
    "report_s": 10.0,
    "threshold_mm": 2100,
    "want_photo": True,
}


class FakePipeline:
    def __init__(self):
        self.reports = []
        self.threads = []
        self.error = None

    def handle(self, report):
        self.reports.append(report)
        self.threads.append(threading.current_thread())
        if self.error:
            raise self.error
        return Reply(**REPLY)


@pytest.fixture
def pipeline():
    return FakePipeline()


@pytest.fixture
def client(pipeline, tmp_path):
    polygon = [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9)]
    config = BridgeConfig(height_mm=2600, polygon=polygon, data_dir=tmp_path)
    with TestClient(create_app(pipeline, config, TOKEN)) as client:
        yield client


def post(client, fields=FIELDS, files=PHOTO, token=TOKEN):
    headers = {} if token is None else {"X-Box-Token": token}
    return client.post(URL, data=fields, files=files, headers=headers)


def test_a_whole_report_is_answered_and_handed_on(client, pipeline):
    response = post(client)
    assert (response.status_code, response.json()) == (200, REPLY)
    (report,) = pipeline.reports
    assert report.samples_mm == (2600, None, 2598, 2601, 2599)
    assert (report.box_id, report.seq, report.mode, report.uptime_s) == ("box-1", 7, "demo", 120)
    assert (report.battery_mv, report.rssi, report.fw_version) == (3900, -61, "box-0.1")
    assert report.photo == b"\xff\xd8photo\xff\xd9"


def test_battery_and_photo_may_be_absent(client, pipeline):
    fields = {name: value for name, value in FIELDS.items() if name != "battery_mv"}
    # A multipart body with no file in it, as the box sends between photos.
    parts = {name: (None, value) for name, value in fields.items()}
    response = client.post(URL, files=parts, headers={"X-Box-Token": TOKEN})
    assert response.status_code == 200
    assert (pipeline.reports[0].battery_mv, pipeline.reports[0].photo) == (None, None)


def test_the_pipeline_runs_off_the_event_loop(client, pipeline):
    loop_thread = client.portal.call(threading.current_thread)
    post(client)
    assert pipeline.threads[0] is not loop_thread


@pytest.mark.parametrize(
    "token", [None, "", "wrong-token-of-thirty-two-charac", TOKEN + "x", "bí mật".encode()]
)
def test_a_wrong_or_missing_token_is_401(client, pipeline, token):
    response = post(client, token=token)
    assert response.status_code == 401
    assert TOKEN not in response.text
    assert pipeline.reports == []


def test_another_box_is_404(client, pipeline):
    assert post(client, fields=FIELDS | {"box_id": "box-9"}).status_code == 404
    assert pipeline.reports == []


@pytest.mark.parametrize(
    "change",
    [
        {"samples_mm": "abc"},
        {"samples_mm": "[]"},
        {"samples_mm": "[" + ",".join(["1"] * 21) + "]"},
        {"samples_mm": "2600"},
        {"samples_mm": "[2600.0]"},
        {"samples_mm": "[true]"},
        {"samples_mm": '["2600"]'},
        {"samples_mm": "[NaN]"},
        {"samples_mm": "[" * 5000},
        {"mode": "turbo"},
        {"seq": "-1"},
        {"seq": "1.5"},
        {"seq": "true"},
        {"seq": "9" * 5000},
        {"uptime_s": "-1"},
        {"uptime_s": ""},
        {"battery_mv": "abc"},
        {"battery_mv": "-1"},
        {"battery_mv": "3.9"},
        {"rssi": "strong"},
        {"fw_version": ""},
        {"fw_version": "a\nb"},
        {"fw_version": "x" * 65},
    ],
    ids=lambda change: next(f"{name}={value[:12]!r}" for name, value in change.items()),
)
def test_a_value_out_of_shape_is_422_and_is_not_echoed(client, pipeline, change, caplog):
    response = post(client, fields=FIELDS | change)
    assert response.status_code == 422
    ((name, value),) = change.items()
    assert response.json() == {"detail": f"bad or missing field: {name}"}
    assert pipeline.reports == []
    if len(value) > 3:
        assert value not in caplog.text


def test_20_samples_are_taken(client, pipeline):
    assert post(client, fields=FIELDS | {"samples_mm": "[" + "1," * 19 + "1]"}).status_code == 200


@pytest.mark.parametrize("missing", sorted(set(FIELDS) - {"battery_mv"}))
def test_a_missing_field_is_422(client, pipeline, missing):
    fields = {name: value for name, value in FIELDS.items() if name != missing}
    assert post(client, fields=fields).status_code == 422
    assert pipeline.reports == []


def test_a_photo_sent_as_text_is_422(client, pipeline):
    assert post(client, fields=FIELDS | {"photo": "abc"}, files=None).status_code == 422
    assert pipeline.reports == []


@pytest.mark.parametrize("size, status", [(MAX_PHOTO_BYTES, 200), (MAX_PHOTO_BYTES + 1, 413)])
def test_the_photo_limit(client, pipeline, size, status):
    assert MAX_PHOTO_BYTES == 300_000
    photo = {"photo": ("box.jpg", b"x" * size, "image/jpeg")}
    assert post(client, files=photo).status_code == status
    assert len(pipeline.reports) == (status == 200)


class Body:
    """A request body that says whether anyone read it."""

    def __init__(self):
        self.read = False

    def __iter__(self):
        self.read = True
        yield b"x"


def send(client, headers):
    """A POST with exactly these headers about its length, and a body that is watched."""
    body = Body()
    sent = {"content-type": "multipart/form-data; boundary=b"} | headers
    request = client.build_request("POST", URL, content=iter(body), headers=sent)
    if "content-length" in headers:
        request.headers.pop("transfer-encoding", None)
    return client.send(request).status_code, body.read


@pytest.mark.parametrize(
    "headers, status",
    [
        ({"content-length": str(MAX_BODY_BYTES + 1)}, 413),
        ({"content-length": "-1"}, 413),
        ({"content-length": "lots"}, 413),
        ({}, 413),  # chunked
    ],
)
def test_the_declared_length_is_judged_before_the_body_is_read(client, headers, status):
    assert send(client, {"X-Box-Token": TOKEN} | headers) == (status, False)


def test_a_stranger_is_turned_away_before_the_body_is_read(client, pipeline):
    assert send(client, {"content-length": "5000000"}) == (401, False)


def test_a_fault_in_the_pipeline_is_500_and_the_bridge_goes_on(client, pipeline, caplog):
    pipeline.error = RuntimeError("boom")
    assert post(client).status_code == 500
    assert "boom" in caplog.text and TOKEN not in caplog.text
    pipeline.error = None
    assert post(client).status_code == 200


def test_rejections_are_logged_now_and_then_without_the_token(client, caplog):
    caplog.set_level(logging.WARNING, logger="box_bridge.server")
    for _ in range(3):
        post(client, token="wrong-token-of-thirty-two-charac")
    (record,) = caplog.records
    assert "401" in record.message and "wrong-token" not in caplog.text


@pytest.mark.parametrize("path", ["/docs", "/openapi.json", "/redoc"])
def test_nothing_else_is_served(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize(
    "content_type, body",
    [
        ("multipart/form-data", b"secret-payload"),  # no boundary
        ("multipart/form-data; boundary=b", b"secret-payload"),
        ("multipart/form-data; boundary=b", b"--b\r\nsecret-payload: 1\r\n\r\nx\r\n--b--\r\n"),
        ("application/json", b'{"secret-payload": 1}'),
    ],
)
def test_a_body_that_is_no_form_is_refused_without_an_echo(
    client, pipeline, content_type, body, caplog
):
    headers = {"X-Box-Token": TOKEN, "content-type": content_type}
    response = client.post(URL, content=body, headers=headers)
    assert response.status_code in (400, 422)
    assert "secret-payload" not in response.text + caplog.text
    assert pipeline.reports == []
