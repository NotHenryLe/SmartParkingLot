"""Database engine and session management."""

import socket
from collections.abc import AsyncGenerator

from asyncpg.exceptions import CannotConnectNowError
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from .config import settings

#: Spec 2026-09-26 section 4.4: every backend connection gets a lock timeout, so
#: a statement stuck behind a row lock fails (SQLSTATE 55P03) instead of hanging
#: its request, the MQTT ingest loop or the mock's startup reset.
CONNECT_ARGS = {"server_settings": {"lock_timeout": str(settings.db_lock_timeout_ms)}}

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    connect_args=CONNECT_ARGS,
)

#: A separate engine for the background services. They hold long-lived tasks and
#: must not exhaust the pool the HTTP handlers share.
worker_engine = create_async_engine(
    settings.database_url, echo=False, poolclass=NullPool, connect_args=CONNECT_ARGS
)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
WorkerSessionLocal = async_sessionmaker(
    worker_engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency. One transaction per request."""
    async with SessionLocal() as session:
        yield session


def constraint_name(exc: IntegrityError) -> str | None:
    """The constraint or unique index behind the error. Only asyncpg's own error, which the
    adapter's is raised from, has it."""
    return getattr(exc.orig.__cause__, "constraint_name", None)


def is_away(exc: Exception) -> bool:
    """Whether the error means that nobody can reach the database now, as while it restarts:
    it refuses or cannot be found, or it ended the connection in use."""
    if isinstance(exc, DBAPIError):
        return exc.connection_invalidated
    return isinstance(exc, ConnectionError | socket.gaierror | CannotConnectNowError)


async def dispose_engines() -> None:
    await engine.dispose()
    await worker_engine.dispose()
