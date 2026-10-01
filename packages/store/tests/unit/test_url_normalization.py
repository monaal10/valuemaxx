"""Normalising a pasted Postgres URL into one asyncpg will actually accept.

A managed Postgres console hands you a URL like

    postgresql://u:p@host/db?sslmode=require&channel_binding=require

Both of those are libpq query parameters. asyncpg is not libpq: it takes an ``ssl``
argument instead and rejects the request outright with

    TypeError: connect() got an unexpected keyword argument 'sslmode'

The failure lands at first connection, which for the API server is ASGI startup —
so the whole deployment fails to boot on a URL the provider told you to use.
Normalising here is the difference between "paste your connection string" working
and a support ticket.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.engine import URL
from valuemaxx.store.engine import normalize_database_url

if TYPE_CHECKING:
    import pytest


def test_the_libpq_ssl_parameters_are_removed() -> None:
    normalized, connect_args = normalize_database_url(
        "postgresql://u:p@h.neon.tech/db?sslmode=require&channel_binding=require"
    )

    assert "sslmode" not in normalized
    assert "channel_binding" not in normalized
    # Not dropped, translated: the connection must still be encrypted.
    assert connect_args == {"ssl": "require"}


def test_the_async_driver_is_selected_when_none_was_given() -> None:
    """A pasted URL names no driver, and SQLAlchemy would default to psycopg2 —
    a sync driver inside an async engine, which fails at import."""
    normalized, _ = normalize_database_url("postgresql://u:p@h/db")

    assert normalized.startswith("postgresql+asyncpg://")


def test_the_async_driver_is_selected_whatever_sqlalchemy_defaults_to(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FOUND IN PRODUCTION: SQLAlchemy 2.1 changed the default Postgres driver from
    psycopg2 to psycopg. The check only knew psycopg2, so a bare URL kept a driver
    nobody installs and every deploy died in its migration step on
    ``No module named 'psycopg'``. Whether a driver was named is a fact about the
    URL, not about SQLAlchemy's default, so the default must not decide it."""

    def sqlalchemy_2_1_default(_self: URL) -> str:
        return "psycopg"

    monkeypatch.setattr(URL, "get_driver_name", sqlalchemy_2_1_default)

    normalized, _ = normalize_database_url("postgresql://u:p@h/db")

    assert normalized.startswith("postgresql+asyncpg://")


def test_an_explicit_driver_is_left_alone() -> None:
    normalized, _ = normalize_database_url("postgresql+psycopg://u:p@h/db")

    assert normalized.startswith("postgresql+psycopg://")


def test_other_query_parameters_survive() -> None:
    normalized, _ = normalize_database_url(
        "postgresql://u:p@h/db?sslmode=require&application_name=valuemaxx"
    )

    assert "application_name=valuemaxx" in normalized


def test_sslmode_disable_is_honoured_rather_than_forced_on() -> None:
    """A local Postgres in a test container has no TLS. Silently requiring it would
    turn a working dev setup into a connection error."""
    _normalized, connect_args = normalize_database_url(
        "postgresql://u:p@localhost/db?sslmode=disable"
    )

    assert connect_args == {}


def test_sqlite_is_untouched() -> None:
    normalized, connect_args = normalize_database_url("sqlite+aiosqlite:///./valuemaxx.db")

    assert normalized == "sqlite+aiosqlite:///./valuemaxx.db"
    assert connect_args == {}


def test_a_url_with_no_ssl_parameters_gains_no_ssl_argument() -> None:
    """Absence is not a request for TLS; asyncpg negotiates on its own."""
    _normalized, connect_args = normalize_database_url("postgresql+asyncpg://u:p@h/db")

    assert connect_args == {}
