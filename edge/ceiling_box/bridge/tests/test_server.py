"""The HTTP side: who gets in, what is accepted, and what the box is told."""

import logging
import re
import select
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from box_bridge import server
from box_bridge.__main__ import SHUTDOWN_GRACE_S, server_for
from box_bridge.pipeline import Reply
from box_bridge.server import MAX_BODY_BYTES, MAX_PHOTO_BYTES, create_app

TOKEN = "a-token-of-thirty-two-characters"
OTHER_TOKEN = "another-boxs-token-of-32-letters"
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
    "measure_in_ms": 1333,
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
def app(pipeline):
    return create_app(pipeline, {"box-1": TOKEN, "box-2": OTHER_TOKEN})


@pytest.fixture
def client(app):
    with TestClient(app) as client:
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


def test_each_token_lets_its_own_box_in(client, pipeline):
    assert post(client, fields=FIELDS | {"box_id": "box-2"}, token=OTHER_TOKEN).status_code == 200
    assert post(client).status_code == 200
    assert [report.box_id for report in pipeline.reports] == ["box-2", "box-1"]


@pytest.mark.parametrize("box_id", ["box-9", "box-2", "BOX-1", ""])
def test_a_token_opens_only_its_own_box(client, pipeline, box_id):
    """A box that was given another's id would vote for the other's bay."""
    assert post(client, fields=FIELDS | {"box_id": box_id}).status_code == 404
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


def test_a_stranger_cannot_make_the_pc_read_a_large_body(client):
    assert send(client, {"content-length": "5000000"}) == (413, False)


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


def test_a_refusal_says_whose_it_was(client, caplog):
    """Among sixty boxes, a status alone does not lead to the wrong one."""
    post(client, token="wrong-token-of-thirty-two-charac")
    post(client, fields=FIELDS | {"box_id": "secret-id"})
    post(client, fields=FIELDS | {"box_id": "box-2", "seq": "x"}, token=OTHER_TOKEN)
    post(client, fields=FIELDS | {"seq": "x"})
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 4
    for line, sender in zip(lines, ("testclient", "box-1", "box-2", "box-1"), strict=True):
        assert sender in line
    assert "secret-id" not in caplog.text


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
    (record,) = [r for r in caplog.records if r.name == "box_bridge.server"]
    assert str(response.status_code) in record.message
    assert pipeline.reports == []


# --- over a real socket: what TestClient cannot show ------------------------------

#: A TCP segment's worth, as the box sends.
PIECE = 1436
WAIT_S = 10


def wait_until(condition):
    deadline = time.monotonic() + WAIT_S
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


class Served:
    """The app under the bridge's own uvicorn, on a free port."""

    def __init__(self, app):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        self.server = server_for(app)
        self.thread = threading.Thread(target=self.server.run, args=([sock],), daemon=True)
        self.thread.start()
        wait_until(lambda: self.server.started)

    def stop(self):
        self.server.should_exit = True
        self.thread.join(WAIT_S)
        assert not self.thread.is_alive()

    def open(self):
        return socket.create_connection(("127.0.0.1", self.port), timeout=WAIT_S)


@contextmanager
def serving(app):
    served = Served(app)
    try:
        yield served
    finally:
        served.stop()


def upload(fields=FIELDS, token=TOKEN, photo_bytes=40_000):
    """The bytes of a report with a photo, as (head, body)."""
    request = httpx.Request(
        "POST",
        "http://box" + URL,
        data=fields,
        files={"photo": ("box.jpg", b"x" * photo_bytes, "image/jpeg")},
        headers={"X-Box-Token": token},
    )
    body = request.read()
    head = f"POST {URL} HTTP/1.1\r\n" + "".join(
        f"{name}: {value}\r\n" for name, value in request.headers.items()
    )
    return (head + "\r\n").encode(), body


def status_of(sock):
    reply = sock.recv(4096)
    return int(reply.split()[1])


def complaints(caplog):
    """What would put a traceback or an error on the console."""
    return [r.getMessage() for r in caplog.records if r.exc_info or r.levelno >= logging.ERROR]


@pytest.mark.parametrize(
    "change, status",
    [
        ({"token": "wrong-token-of-thirty-two-charac"}, 401),
        ({"token": ""}, 401),
        ({"fields": FIELDS | {"box_id": "box-9"}}, 404),
    ],
)
def test_a_refused_box_can_finish_its_upload_and_read_why(app, pipeline, change, status):
    head, body = upload(**change)
    with serving(app) as served, served.open() as sock:
        sock.sendall(head)
        half = len(body) // 2
        for start in range(0, half, PIECE):
            sock.sendall(body[start : min(start + PIECE, half)])
        # An answer now, with the box still sending, would reach it as a reset.
        assert not select.select([sock], [], [], 0.2)[0]
        for start in range(half, len(body), PIECE):
            sock.sendall(body[start : start + PIECE])
        assert status_of(sock) == status
    assert pipeline.reports == []


def test_a_dropped_upload_is_one_line_and_no_traceback(app, pipeline, caplog):
    head, body = upload()
    with serving(app) as served:
        for _ in range(3):
            with served.open() as sock:
                sock.sendall(head + body[:PIECE])
        with served.open() as sock:
            sock.sendall(b"".join(upload()))
            assert status_of(sock) == 200
    assert complaints(caplog) == []
    lines = [r for r in caplog.records if "dropped" in r.getMessage()]
    assert len(lines) == 1 and len(pipeline.reports) == 1


@pytest.mark.parametrize("token, status", [(TOKEN, 408), ("wrong", 401)])
def test_a_stalled_upload_is_given_up(app, pipeline, monkeypatch, token, status):
    monkeypatch.setattr(server, "BODY_TIMEOUT_S", 0.2)
    head, body = upload(token=token)
    with serving(app) as served, served.open() as sock:
        sock.sendall(head + body[:PIECE])
        assert status_of(sock) == status
        while sock.recv(4096):  # ends only if the server closes the connection
            pass
    assert pipeline.reports == []


def test_the_box_gives_up_on_an_upload_before_the_bridge_does():
    """Otherwise a slow upload that the box would still finish is answered with 408.
    The firmware's own limit is read from its source."""
    net_c = (Path(__file__).parents[2] / "firmware/main/net.c").read_text(encoding="utf-8")
    assert "#define UPLOAD_US (TIMEOUT_MS * " in net_c
    box_s = int(re.search(r"#define TIMEOUT_MS (\d+)", net_c)[1]) / 1000
    # Half a second at least for what the box has written and the bridge has not seen.
    assert box_s + 0.5 <= server.BODY_TIMEOUT_S < SHUTDOWN_GRACE_S


def test_shutting_down_during_a_stalled_upload_prints_no_traceback(app, monkeypatch, caplog):
    assert server.BODY_TIMEOUT_S < SHUTDOWN_GRACE_S
    monkeypatch.setattr(server, "BODY_TIMEOUT_S", 0.3)
    head, body = upload()
    served = Served(app)
    with served.open() as sock:
        sock.sendall(head + body[:PIECE])
        wait_until(lambda: served.server.server_state.tasks)
        served.stop()
    assert complaints(caplog) == []
