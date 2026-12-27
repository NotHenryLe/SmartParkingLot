"""The bodies the firmware's C code writes, against the bridge's real parser. The
host test (firmware/host_test) compares its output with these files byte for byte."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from box_bridge.config import BridgeConfig
from box_bridge.pipeline import Reply
from box_bridge.server import PATH, create_app

FIXTURES = Path(__file__).parents[2] / "firmware" / "host_test" / "fixtures"
TOKEN = "a-token-of-thirty-two-characters"


@pytest.mark.parametrize(
    "name, mode, battery_mv, photo",
    [
        ("report_photo", "demo", 3900, b"\xff\xd8photo\xff\xd9"),
        ("report", "saver", None, None),
    ],
)
def test_the_bridge_reads_what_the_firmware_writes(tmp_path, name, mode, battery_mv, photo):
    received = []

    class Pipeline:
        def handle(self, report):
            received.append(report)
            return Reply(
                mode="demo", measure_s=2.0, report_s=10.0, threshold_mm=2100, want_photo=False
            )

    config = BridgeConfig(height_mm=2600, polygon=[(0, 0), (1, 0), (1, 1)], data_dir=tmp_path)
    headers = {
        "X-Box-Token": TOKEN,
        "Content-Type": "multipart/form-data; boundary=spl-box-fixture",
    }
    with TestClient(create_app(Pipeline(), config, TOKEN)) as client:
        body = (FIXTURES / f"{name}.multipart").read_bytes()
        response = client.post(PATH, content=body, headers=headers)
    assert response.status_code == 200, response.text
    (report,) = received
    assert (report.box_id, report.seq, report.mode) == ("box-1", 7, mode)
    assert report.samples_mm == (2600, None, 2598, 2601, 2599)
    assert (report.battery_mv, report.rssi, report.uptime_s) == (battery_mv, -61, 120)
    assert (report.fw_version, report.photo) == ("box-0.1", photo)
