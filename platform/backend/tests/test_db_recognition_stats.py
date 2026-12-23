"""Measured confidence, statistics and compare against PostgreSQL - plan 4c, Task 9."""

import base64
import struct

import pytest

from .db_helpers import api, auth_headers
from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis
from .test_db_recognition_labels import uploaded
from .test_db_recognitions_api import no_stored_files, stub_analyze  # noqa: F401

pytestmark = pytest.mark.db


async def label(client, headers, rid: int, **body):
    response = await client.patch(f"/api/v1/recognitions/{rid}/label", json=body, headers=headers)
    assert response.status_code == 200, response.text


def vector(*values: float) -> str:
    padded = list(values) + [0.0] * (768 - len(values))
    return base64.b64encode(struct.pack("<768f", *padded)).decode()


def field_stats(body: dict, name: str) -> dict:
    return next(f for f in body["fields"] if f["field"] == name)


async def test_db_stats_counts_only_labelled_usable(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        right = await uploaded(client, headers, monkeypatch)
        wrong = await uploaded(client, headers, monkeypatch)
        unusable = await uploaded(client, headers, monkeypatch)
        await uploaded(client, headers, monkeypatch)  # never labelled
        await label(client, headers, right, plate="51K12345")
        await label(client, headers, wrong, plate="51K99999")
        await label(client, headers, unusable, unusable=True)
        response = await client.get("/api/v1/recognitions/stats", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["n_confirmed"], body["n_unusable"], body["min_n"]) == (2, 1, 20)
    plate = field_stats(body, "plate")
    assert (plate["n"], plate["correct"], plate["accuracy"]) == (2, 1, 0.5)
    assert len(body["reliability"]) == 4 * 5
    assert [m["n"] for m in body["model_sets"]] == [4]


async def test_stats_counts_a_typed_display_plate_as_exact(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        rid = await uploaded(client, headers, monkeypatch)
        await label(client, headers, rid, plate="51k-123.45")
        body = (await client.get("/api/v1/recognitions/stats", headers=headers)).json()
    plate = field_stats(body, "plate")
    assert (plate["n"], plate["correct"]) == (1, 1)


async def test_db_stats_filter_by_model_set(fresh_db, monkeypatch):
    headers = await auth_headers()
    other = analysis(models={"vehicle_detector": "2", "plate_detector": "1", "plate_reader": "1"})
    async with api() as client:
        first = await uploaded(client, headers, monkeypatch)
        second = await uploaded(client, headers, monkeypatch, other)
        await label(client, headers, first, plate="51K12345")
        await label(client, headers, second, plate="51K12345")
        everything = (await client.get("/api/v1/recognitions/stats", headers=headers)).json()
        set_of_second = (
            await client.get(f"/api/v1/recognitions/{second}", headers=headers)
        ).json()["model_set"]
        filtered = (
            await client.get(
                "/api/v1/recognitions/stats", params={"model_set": set_of_second}, headers=headers
            )
        ).json()
    assert field_stats(everything, "plate")["n"] == 2
    assert field_stats(filtered, "plate")["n"] == 1
    assert len(filtered["model_sets"]) == 2


async def test_db_stats_filter_by_date(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        rid = await uploaded(client, headers, monkeypatch)
        await label(client, headers, rid, plate="51K12345")
        future = await client.get(
            "/api/v1/recognitions/stats",
            params={"date_from": "2999-01-01T00:00:00Z"},
            headers=headers,
        )
    assert future.json()["n_confirmed"] == 0
    assert future.json()["model_sets"] == []


async def test_db_result_carries_its_measured_line(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        first = await uploaded(client, headers, monkeypatch)
        await label(client, headers, first, plate="51K12345")
        second = await uploaded(client, headers, monkeypatch)
        body = (await client.get(f"/api/v1/recognitions/{second}", headers=headers)).json()
    plate = next(f for f in body["vehicles"][0]["fields"] if f["field"] == "plate")
    assert plate["measured"]["n"] == 1
    assert plate["measured"]["correct"] == 1
    assert (plate["measured"]["bucket_low"], plate["measured"]["bucket_high"]) == (0.95, 1.0)
    assert plate["measured"]["enough"] is False


async def test_db_upload_response_has_a_measured_line(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        stub_analyze(monkeypatch)
        from .test_db_recognitions_api import upload

        body = (await upload(client, headers)).json()
    plate = next(f for f in body["vehicles"][0]["fields"] if f["field"] == "plate")
    assert plate["measured"]["n"] == 0
    assert plate["measured"]["ci_low"] is None


async def test_db_compare_same_vehicle(fresh_db, monkeypatch):
    headers = await auth_headers()
    result = analysis(vehicles=[vehicle_analysis(embedding_b64=vector(1.0, 2.0, 3.0))])
    async with api() as client:
        a = await uploaded(client, headers, monkeypatch, result)
        b = await uploaded(client, headers, monkeypatch, result)
        response = await client.post(
            "/api/v1/recognitions/compare", json={"a": a, "b": b}, headers=headers
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["similarity"] == pytest.approx(1.0)
    assert body["appearance"] == "match"
    assert body["plates_match"] is True
    assert body["class_agree"] is True
    assert body["color_compatible"] is True
    assert body["reasons"] == [
        "Plates match (51K-123.45).",
        "Colours are compatible (white, white).",
        "Body types agree (sedan).",
        "Similarity 1.00.",
    ]


async def test_db_compare_different_plates(fresh_db, monkeypatch):
    headers = await auth_headers()
    other = analysis(
        vehicles=[vehicle_analysis(plates=[plate_analysis(norm="30A12345", display="30A-123.45")])]
    )
    async with api() as client:
        a = await uploaded(client, headers, monkeypatch)
        b = await uploaded(client, headers, monkeypatch, other)
        response = await client.post(
            "/api/v1/recognitions/compare", json={"a": a, "b": b}, headers=headers
        )
    body = response.json()
    assert body["plates_match"] is False
    assert body["similarity"] is None
    assert body["appearance"] == "unknown"
    assert body["reasons"][0] == "Plates differ (51K-123.45 vs 30A-123.45)."


async def test_db_compare_no_vehicle_and_unreadable_plate(fresh_db, monkeypatch):
    headers = await auth_headers()
    empty = analysis(vehicles=[], standalone_plates=[])
    async with api() as client:
        a = await uploaded(client, headers, monkeypatch)
        b = await uploaded(client, headers, monkeypatch, empty)
        response = await client.post(
            "/api/v1/recognitions/compare", json={"a": a, "b": b}, headers=headers
        )
    body = response.json()
    assert body["plates_match"] is None
    assert body["class_agree"] is None
    assert body["color_compatible"] is None
    assert body["view_b"] is None
    assert body["reasons"] == [
        "A plate could not be read on one side.",
        "No vehicle was found in one of the photos.",
    ]


async def test_db_compare_a_vehicle_without_a_plate(fresh_db, monkeypatch):
    """A car is found on side B but no plate on it: the plates cannot be compared, and taken as
    an exit the capture would hold the barrier for an unreadable exit plate (R4)."""
    headers = await auth_headers()
    plateless = analysis(vehicles=[vehicle_analysis(plates=[])], standalone_plates=[])
    async with api() as client:
        a = await uploaded(client, headers, monkeypatch)
        b = await uploaded(client, headers, monkeypatch, plateless)
        response = await client.post(
            "/api/v1/recognitions/compare", json={"a": a, "b": b}, headers=headers
        )
    body = response.json()
    assert response.status_code == 200, response.text
    assert body["plates_match"] is None
    assert body["class_agree"] is True
    assert body["exit_outcome"] == "Barrier would hold: exit plate unreadable."


async def test_db_compare_unknown_id(fresh_db, monkeypatch):
    headers = await auth_headers()
    async with api() as client:
        a = await uploaded(client, headers, monkeypatch)
        response = await client.post(
            "/api/v1/recognitions/compare", json={"a": a, "b": 9999}, headers=headers
        )
    assert response.status_code == 404
