"""The storage port — async engine + sessionmaker construction (§9).

Storage is configurable behind a port: the production store is Postgres (asyncpg
driver), and a SQLite/aiosqlite URL is accepted for the driver-agnostic unit path.
Both return a :class:`~sqlalchemy.ext.asyncio.AsyncEngine`, so every repository is
written once against the async session API and never against a concrete driver.

A repository takes an ``async_sessionmaker`` (not a bare engine) so it owns the
unit-of-work boundary per call — one transaction per repository operation — which
keeps tenant isolation and idempotent upserts atomic.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

if TYPE_CHECKING:
    from sqlite3 import Connection as SQLiteConnection


# libpq query parameters asyncpg does not accept. A managed Postgres console hands
# you a URL carrying both; asyncpg takes an `ssl` argument instead and refuses the
# whole connection with "unexpected keyword argument 'sslmode'" — at first connect,
# which for the API server is ASGI startup.
_LIBPQ_SSL_PARAMS = ("sslmode", "channel_binding")
_SSL_OFF = frozenset({"disable", "allow", "prefer"})


def normalize_database_url(url: str) -> tuple[str, dict[str, object]]:
    """Turn a pasted Postgres URL into one asyncpg accepts.

    Returns the rewritten URL and the ``connect_args`` that carry what was removed.
    TLS is translated, never dropped: ``sslmode=require`` becomes ``ssl="require"``.
    A URL that asked for no TLS keeps asking for none, so a local test container
    does not suddenly fail to connect.

    Non-Postgres URLs are returned untouched.
    """
    parsed = make_url(url)
    if not parsed.get_backend_name().startswith("postgresql"):
        return url, {}

    query = dict(parsed.query)
    requested = [str(query.pop(name)) for name in _LIBPQ_SSL_PARAMS if name in query]
    parsed = parsed.set(query=query)

    if "+" not in url.split("://", 1)[0]:
        # A pasted URL names no driver, so SQLAlchemy would pick its own default:
        # psycopg2 before 2.1, psycopg from 2.1. Neither is installed, and the
        # failure lands at import rather than at connect, so the error points nowhere
        # useful. Decide from the URL itself, never from whatever SQLAlchemy defaults
        # to - asking it is how a dependency release broke every deploy.
        parsed = parsed.set(drivername="postgresql+asyncpg")

    connect_args: dict[str, object] = {}
    wanted = next((mode for mode in requested if mode not in _SSL_OFF), None)
    if wanted:
        connect_args["ssl"] = "require"
    return parsed.render_as_string(hide_password=False), connect_args


def create_engine(url: str, *, echo: bool = False) -> AsyncEngine:
    """Create an async engine for a storage URL (Postgres in prod, SQLite for unit).

    Args:
        url: a SQLAlchemy async URL, e.g. ``postgresql+asyncpg://...`` or
            ``sqlite+aiosqlite://``.
        echo: when True, log every emitted statement (debugging only).

    Returns:
        An :class:`~sqlalchemy.ext.asyncio.AsyncEngine` bound to the URL.
    """
    normalized, connect_args = normalize_database_url(url)
    parsed = make_url(normalized)
    if parsed.get_backend_name() == "sqlite":
        connect_args["timeout"] = 30
    engine = create_async_engine(
        normalized,
        echo=echo,
        future=True,
        **({"connect_args": connect_args} if connect_args else {}),
    )
    if parsed.get_backend_name() == "sqlite":
        _configure_sqlite(engine)
    return engine


def _configure_sqlite(engine: AsyncEngine) -> None:
    """Make the supported dev store tolerate concurrent gateway ingestion."""

    event.listen(engine.sync_engine, "connect", _set_sqlite_pragmas)


def _set_sqlite_pragmas(dbapi_connection: SQLiteConnection, _record: object) -> None:
    """Apply per-connection SQLite writer-safety settings."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
    finally:
        cursor.close()


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Build an ``async_sessionmaker`` over an engine (the repository constructor arg).

    ``expire_on_commit=False`` keeps returned attribute values readable after the
    unit of work commits, so a mapper can build a domain object from a just-written
    row without a second round-trip.
    """
    return async_sessionmaker(engine, expire_on_commit=False)


__all__ = ["create_engine", "create_sessionmaker", "normalize_database_url"]
