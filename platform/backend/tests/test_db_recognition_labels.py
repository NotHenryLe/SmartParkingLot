"""Labelling a recognition and the editable recognition settings - plan 4c, Task 8."""

import pytest
from sp_schemas import UserRole
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import AuditLog

from .db_helpers import api, auth_headers
from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis
from .test_db_recognitions_api import no_stored_files, stub_analyze, upload  # noqa: F401

pytestmark = pytest.mark.db


async def audit_rows(action: str) -> list[AuditLog]:
    async with WorkerSessionLocal() as db:
        rows = await db.execute(
            select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id)
        )
        return list(rows.scalars())


async def uploaded(client, headers, monkeypatch, result=None) -> int:
    stub_analyze(monkeypatch, result)
    response = await upload(client, headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_db_label_confirms_and_audits(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        rid = await uploaded(client, headers, monkeypatch)
        response = await client.patch(
            f"/api/v1/recognitions/{rid}/label", json={"plate": "59h1-609.19"}, headers=headers
        )
    assert response.status_code == 200, response.text
    label = response.json()["label"]
    assert label["plate"] == "59H160919"
    assert label["labelled_by"] == "operator"
    rows = await audit_rows("recognition.label")
    assert len(rows) == 1
    assert rows[0].entity == "recognition"
    assert rows[0].entity_id == str(rid)
    assert rows[0].detail["before"] is None
    assert rows[0].detail["after"]["plate"] == "59H160919"


async def test_db_relabel_keeps_history(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        rid = await uploaded(client, headers, monkeypatch)
        await client.patch(
            f"/api/v1/recognitions/{rid}/label", json={"plate": "51K12345"}, headers=headers
        )
        second = await client.patch(
            f"/api/v1/recognitions/{rid}/label", json={"unusable": True}, headers=headers
        )
    assert second.json()["label"]["plate"] is None
    assert second.json()["label"]["unusable"] is True
    rows = await audit_rows("recognition.label")
    assert len(rows) == 2
    assert rows[1].detail["before"]["plate"] == "51K12345"
    assert rows[1].detail["after"]["unusable"] is True


async def test_db_viewer_cannot_label(fresh_db, monkeypatch):
    operator = await auth_headers()
    viewer = await auth_headers(UserRole.VIEWER)
    async with api() as client:
        rid = await uploaded(client, operator, monkeypatch)
        response = await client.patch(
            f"/api/v1/recognitions/{rid}/label", json={"unusable": True}, headers=viewer
        )
    assert response.status_code == 403
    assert await audit_rows("recognition.label") == []


async def test_db_label_unknown_recognition(fresh_db):
    headers = await auth_headers()
    async with api() as client:
        response = await client.patch(
            "/api/v1/recognitions/9999/label", json={"unusable": True}, headers=headers
        )
    assert response.status_code == 404


async def test_db_settings_default_then_saved(fresh_db):
    admin = await auth_headers(UserRole.ADMIN)
    async with api() as client:
        first = await client.get("/api/v1/settings/recognition", headers=admin)
        assert first.status_code == 200
        assert first.json()["plate_read"] == 0.7
        body = {**first.json(), "plate_read": 0.6}
        put = await client.put("/api/v1/settings/recognition", json=body, headers=admin)
        assert put.status_code == 200, put.text
        assert put.json()["plate_read"] == 0.6
        again = await client.get("/api/v1/settings/recognition", headers=admin)
    assert again.json()["plate_read"] == 0.6
    rows = await audit_rows("settings.recognition")
    assert len(rows) == 1
    assert rows[0].entity == "recognition_settings"
    assert rows[0].entity_id == "1"
    assert rows[0].detail == {"changed": {"plate_read": [0.7, 0.6]}}


async def test_db_operator_cannot_put_settings(fresh_db):
    operator = await auth_headers()
    async with api() as client:
        current = (await client.get("/api/v1/settings/recognition", headers=operator)).json()
        response = await client.put(
            "/api/v1/settings/recognition", json=current, headers=operator
        )
    assert response.status_code == 403


async def test_db_put_refuses_read_above_high(fresh_db):
    admin = await auth_headers(UserRole.ADMIN)
    async with api() as client:
        current = (await client.get("/api/v1/settings/recognition", headers=admin)).json()
        response = await client.put(
            "/api/v1/settings/recognition",
            json={**current, "plate_read": 0.9, "plate_high": 0.8},
            headers=admin,
        )
        after = await client.get("/api/v1/settings/recognition", headers=admin)
    assert response.status_code == 422
    assert "plate_read must not exceed plate_high" in response.text
    assert after.json()["plate_read"] == 0.7
    assert await audit_rows("settings.recognition") == []


async def test_db_new_settings_rejudge_old_results(fresh_db, monkeypatch):
    result = analysis(vehicles=[vehicle_analysis(plates=[plate_analysis(conf=0.80)])])
    admin = await auth_headers(UserRole.ADMIN)
    async with api() as client:
        rid = await uploaded(client, admin, monkeypatch, result)

        def plate_level(body):
            return next(f for f in body["vehicles"][0]["fields"] if f["field"] == "plate")["level"]

        before = (await client.get(f"/api/v1/recognitions/{rid}", headers=admin)).json()
        current = (await client.get("/api/v1/settings/recognition", headers=admin)).json()
        await client.put(
            "/api/v1/settings/recognition", json={**current, "plate_high": 0.79}, headers=admin
        )
        after = (await client.get(f"/api/v1/recognitions/{rid}", headers=admin)).json()
    assert plate_level(before) == "medium"
    assert plate_level(after) == "high"
