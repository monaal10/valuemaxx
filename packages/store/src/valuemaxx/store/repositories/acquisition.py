"""Tenant-keyed first campaign receipt; retries never overwrite provenance."""

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from valuemaxx.core.acquisition import AcquisitionRecord
from valuemaxx.store.repositories._base import BaseRepository
from valuemaxx.store.tables import acquisition


class PgAcquisitionRepository(BaseRepository):
    """Persist one immutable campaign receipt per authenticated tenant."""

    async def append(self, record: AcquisitionRecord) -> None:
        """Insert once atomically, including across concurrent redeliveries."""
        values = record.model_dump()
        async with self._sessions.begin() as session:
            dialect = session.bind.dialect.name
            if dialect == "postgresql":
                statement = (
                    pg_insert(acquisition)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=["tenant_id"])
                )
            elif dialect == "sqlite":
                statement = (
                    sqlite_insert(acquisition)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=["tenant_id"])
                )
            else:
                raise ValueError("unsupported acquisition database dialect")
            await session.execute(statement)
