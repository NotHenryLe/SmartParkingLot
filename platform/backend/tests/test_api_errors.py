"""The API's shared error answers - spec 2026-09-26 section 5.2. A tiny app with
the net installed raises each database error the way SQLAlchemy's asyncpg
adapter does."""

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.api import errors
from app.db import constraint_name
from app.main import app


class DriverError(Exception):
    """The driver's error, carrying its SQLSTATE as the asyncpg adapter's does."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__(f"SQLSTATE {sqlstate}")
        self.sqlstate = sqlstate


def failing_app(error: Exception) -> FastAPI:
    failing = FastAPI()
    errors.install(failing)

    @failing.get("/")
    async def route() -> None:
        raise error

    return failing


async def answer(error: Exception) -> httpx.Response:
    transport = httpx.ASGITransport(app=failing_app(error), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/")


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (IntegrityError("INSERT", {}, DriverError("23505")), 409, errors.CONFLICT_DETAIL),
        (IntegrityError("INSERT", {}, DriverError("23503")), 409, errors.CONFLICT_DETAIL),
        (DBAPIError("SELECT", {}, DriverError("55P03")), 503, errors.BUSY_DETAIL),
    ],
    ids=["unique", "foreign key", "lock timeout"],
)
async def test_a_race_answers_409_and_a_lock_timeout_503(error, status, detail):
    response = await answer(error)
    assert (response.status_code, response.json()) == (status, {"detail": detail})


@pytest.mark.parametrize(
    "error",
    [
        IntegrityError("INSERT", {}, DriverError("23502")),
        DBAPIError("SELECT", {}, DriverError("08006")),
    ],
    ids=["not null: a bug, not a race", "a lost connection"],
)
async def test_any_other_database_error_is_still_a_500(error):
    assert (await answer(error)).status_code == 500


def test_the_constraint_behind_an_error_is_named():
    """The adapter raises its own error from asyncpg's, which has the name."""
    plain = DriverError("23505")
    assert constraint_name(IntegrityError("INSERT", {}, plain)) is None
    plain.__cause__ = cause = DriverError("23505")
    assert constraint_name(IntegrityError("INSERT", {}, plain)) is None
    cause.constraint_name = "uq_something"
    assert constraint_name(IntegrityError("INSERT", {}, plain)) == "uq_something"


def test_the_app_installs_both_handlers():
    assert app.exception_handlers[IntegrityError] is errors.integrity_error
    assert app.exception_handlers[DBAPIError] is errors.lock_timeout


def test_a_422_is_shaped_like_fastapis_own():
    exc = errors.unprocessable([{"loc": ["body", "name"], "msg": "x", "type": "value_error"}])
    assert (exc.status_code, exc.detail[0]["loc"]) == (422, ["body", "name"])
