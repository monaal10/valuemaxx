"""Driver-specific engine safety settings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import text
from valuemaxx.store.engine import create_engine

if TYPE_CHECKING:
    from pathlib import Path


async def test_sqlite_uses_wal_and_a_busy_timeout(tmp_path: Path) -> None:
    """Concurrent dev ingest waits for the writer instead of dropping locked writes."""
    database = tmp_path / "concurrent.db"
    engine = create_engine(f"sqlite+aiosqlite:///{database}")
    try:
        async with engine.connect() as connection:
            journal_mode = (await connection.execute(text("PRAGMA journal_mode"))).scalar_one()
            busy_timeout = (await connection.execute(text("PRAGMA busy_timeout"))).scalar_one()
        assert str(journal_mode).lower() == "wal"
        assert int(busy_timeout) >= 5_000
    finally:
        await engine.dispose()
