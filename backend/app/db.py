"""Async engine and session handling."""

from collections.abc import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.config import ConfigError, get_settings


def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
    # SQLite ignores foreign keys unless this pragma is set on every connection.
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_engine(url: str, *, echo: bool = False) -> AsyncEngine:
    """Create an engine. For SQLite, enforce foreign keys; for in-memory SQLite, share one
    connection so every session sees the same database."""
    kwargs: dict = {"echo": echo}
    if url.startswith("sqlite") and ":memory:" in url:
        kwargs["poolclass"] = StaticPool
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_async_engine(url, **kwargs)
    if url.startswith("sqlite"):
        event.listen(engine.sync_engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: objects stay readable after commit without a new query,
    # which async code cannot do implicitly.
    return async_sessionmaker(engine, expire_on_commit=False)


async def check_schema(session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Fail at startup with a clear message when the tables do not exist yet."""
    try:
        async with session_factory() as session:
            await session.execute(text("SELECT 1 FROM access_requests LIMIT 1"))
    except OperationalError as exc:
        raise ConfigError(
            "The database has no schema (or cannot be opened). Run `alembic upgrade head` "
            f"from backend/ first. Database error: {exc.orig}"
        ) from None


engine = create_engine(get_settings().database_url)
SessionFactory = create_session_factory(engine)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Yield one session per unit of work (used as a FastAPI dependency from module 2)."""
    async with SessionFactory() as session:
        yield session
