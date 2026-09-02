"""PgIngestKeyRepository — persistence for issued ingest keys.

One method here breaks the tenant-scoping rule every other repository follows, and
it does so deliberately: :meth:`tenant_for_hash` is how a request DISCOVERS which
tenant it belongs to, so it cannot already know. Everything else is scoped as usual,
including revocation — otherwise one tenant could kill another's credential by
guessing an id.

No method takes or returns the key itself. The key exists once, in the response that
issued it; what lives here is a SHA-256 hash and enough non-secret material to talk
about the key in a UI.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select, update
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.ingest_key import IngestKeyRecord
from valuemaxx.store.mappers import as_opt_utc, as_utc
from valuemaxx.store.repositories._base import BaseRepository, upsert_stmt
from valuemaxx.store.tables import ingest_key as ingest_key_table
from valuemaxx.store.tenant_guard import require_tenant

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime


class PgIngestKeyRepository(BaseRepository):
    """Async SQLAlchemy persistence for issued ingest keys."""

    async def append(self, record: IngestKeyRecord, *, label: str = "") -> None:
        """Store one issued key. Re-storing the same key is a no-op."""
        values: dict[str, object] = {
            "id": record.id,
            "tenant_id": record.tenant_id,
            "key_hash": record.key_hash,
            "fingerprint": record.fingerprint,
            "label": label,
            "created_at": record.created_at,
            "revoked_at": record.revoked_at,
        }
        async with self._sessions.begin() as session:
            await session.execute(
                upsert_stmt(session, ingest_key_table, values, ["tenant_id", "id"])
            )

    async def tenant_for_hash(self, key_hash: str) -> TenantId | None:
        """Resolve an active key's hash to the tenant that owns it.

        DELIBERATELY NOT tenant-scoped: this is the lookup that establishes the
        tenant in the first place, so there is nothing to scope by yet. The safety
        comes from the hash being 190 bits of our own randomness and from the
        globally-unique constraint on the column — a hash resolves to one tenant or
        to nobody.

        A revoked key resolves to nobody. There is no grace period on a credential.
        """
        stmt = select(ingest_key_table.c.tenant_id).where(
            ingest_key_table.c.key_hash == key_hash,
            ingest_key_table.c.revoked_at.is_(None),
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).first()
        return TenantId(row[0]) if row is not None else None

    async def list_for_tenant(self, tenant_id: TenantId) -> Sequence[IngestKeyRecord]:
        """Every key the tenant has ever issued, revoked ones included.

        A revoked key stays listed on purpose: one that silently vanished would read
        as "was I hacked?" rather than "I revoked that".
        """
        stmt = require_tenant(
            select(ingest_key_table).order_by(ingest_key_table.c.created_at),
            tenant_id,
            ingest_key_table,
        )
        async with self._sessions() as session:
            rows = (await session.execute(stmt)).mappings().all()
        return [
            IngestKeyRecord(
                tenant_id=TenantId(row["tenant_id"]),
                id=row["id"],
                key_hash=row["key_hash"],
                fingerprint=row["fingerprint"],
                # SQLite's DBAPI hands back naive datetimes where Postgres keeps
                # the zone; the core models forbid naive ones. Same coercion the
                # mappers use, for the same reason.
                created_at=as_utc(row["created_at"]),
                revoked_at=as_opt_utc(row["revoked_at"]),
            )
            for row in rows
        ]

    async def revoke(self, tenant_id: TenantId, key_id: str, *, revoked_at: datetime) -> None:
        """Revoke one of the tenant's own keys.

        Scoped, unlike the resolve path: without the tenant predicate any caller
        could kill any other tenant's credential by guessing an id.
        """
        stmt = require_tenant(
            update(ingest_key_table).where(ingest_key_table.c.id == key_id),
            tenant_id,
            ingest_key_table,
        ).values(revoked_at=revoked_at)
        async with self._sessions.begin() as session:
            await session.execute(stmt)


__all__ = ["PgIngestKeyRepository"]
