"""HTTP answers the routes share - spec 2026-09-26 section 5.

UNPROCESSABLE and unprocessable() shape a 422 like FastAPI's own validation
errors. The two exception handlers are the net for what slips between a
route's own checks and its commit: a unique or foreign-key violation from a
change saved at the same moment answers 409, and a statement that gave up
waiting for a lock (DB_LOCK_TIMEOUT_MS) answers 503. Every other error still
ends as a 500 with its traceback.
"""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError

log = logging.getLogger(__name__)

#: Starlette deprecates HTTP_422_UNPROCESSABLE_ENTITY, and its replacement,
#: HTTP_422_UNPROCESSABLE_CONTENT, is missing from the Starlette versions
#: fastapi>=0.115 allows. So neither name is used.
UNPROCESSABLE = 422

#: PostgreSQL's SQLSTATE codes (its manual's appendix A).
UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"
LOCK_NOT_AVAILABLE = "55P03"

CONFLICT_DETAIL = "This conflicts with a change saved at the same time. Reload and try again."
BUSY_DETAIL = "The record is busy. Try again in a moment."


def unprocessable(errors: list[dict]) -> HTTPException:
    """A 422 shaped like FastAPI's own validation errors, so the settings page
    reads both the same way. A model-level error has loc ["body"]."""
    return HTTPException(UNPROCESSABLE, errors)


def _sqlstate(exc: DBAPIError) -> str | None:
    """The SQLSTATE behind a database error, as the asyncpg adapter records it."""
    return getattr(exc.orig, "sqlstate", None)


async def integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
    """409 for a unique or foreign-key violation. Anything else is raised again,
    to end as a 500."""
    if _sqlstate(exc) not in (UNIQUE_VIOLATION, FOREIGN_KEY_VIOLATION):
        raise exc
    constraint = getattr(exc.orig.__cause__, "constraint_name", None)
    log.warning(
        "a change conflicted with one saved at the same time",
        extra={"constraint": constraint, "path": request.url.path},
    )
    return JSONResponse(status_code=409, content={"detail": CONFLICT_DETAIL})


async def lock_timeout(request: Request, exc: DBAPIError) -> JSONResponse:
    """503 for a statement that gave up waiting for a lock. Anything else is
    raised again, to end as a 500."""
    if _sqlstate(exc) != LOCK_NOT_AVAILABLE:
        raise exc
    log.warning("a request gave up waiting for a lock", extra={"path": request.url.path})
    return JSONResponse(status_code=503, content={"detail": BUSY_DETAIL})


def install(app: FastAPI) -> None:
    """Register both handlers. IntegrityError is a DBAPIError, and Starlette uses
    the handler of the nearest class in an exception's MRO, so an IntegrityError
    never reaches lock_timeout."""
    app.add_exception_handler(IntegrityError, integrity_error)
    app.add_exception_handler(DBAPIError, lock_timeout)
