"""Database engine and session management."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from .config import settings

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)

#: A separate engine for the background services. They hold long-lived tasks and
#: must not exhaust the pool the HTTP handlers share.
worker_engine = create_async_engine(
    settings.database_url, echo=False, poolclass=NullPool
)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
WorkerSessionLocal = async_sessionmaker(
    worker_engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency. One transaction per request."""
    async with SessionLocal() as session:
        yield session


async def dispose_engines() -> None:
    await engine.dispose()
    await worker_engine.dispose()
