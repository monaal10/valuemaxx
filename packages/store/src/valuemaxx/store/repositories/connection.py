"""PgConnectionRepository — inbound connections to third-party apps.

Like :class:`PgIngestKeyRepository`, one method here breaks the tenant-scoping rule
every other repository follows, and does so deliberately:
:meth:`resolve_by_token_hash` is how an inbound webhook DISCOVERS which tenant it
belongs to, so it cannot already know. Everything else is scoped, revocation included
— otherwise one tenant could kill another's connection by guessing an id.

No OAuth token is stored here and none ever will be. The inbound URL is the
credential; what lives here is its SHA-256 hash.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select, update
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.connection import ConnectionRecord, ConnectionStatus
from valuemaxx.store.mappers import as_opt_utc, as_utc
from valuemaxx.store.repositories._base import BaseRepository, as_row, upsert_stmt
from valuemaxx.store.tables import connection as connection_table
from valuemaxx.store.tenant_guard import require_tenant

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime


def _opt_str(value: object) -> str | None:
    return None if value is None else str(value)


def _load(raw: object) -> ConnectionRecord:
    row = as_row(raw)  # type: ignore[arg-type]
    return ConnectionRecord(
        tenant_id=TenantId(row["tenant_id"]),  # type: ignore[arg-type]
        id=str(row["id"]),
        provider=str(row["provider"]),
        status=ConnectionStatus(str(row["status"])),
        inbound_token_hash=str(row["inbound_token_hash"]),
        fingerprint=str(row["fingerprint"]),
        label=str(row["label"]),
        signing_secret_ciphertext=_opt_str(row["signing_secret_ciphertext"]),
        signing_secret_nonce=_opt_str(row["signing_secret_nonce"]),
        created_by=str(row["created_by"]),
        # SQLite's DBAPI hands back naive datetimes where Postgres keeps the zone;
        # the core models forbid naive ones.
        created_at=as_utc(row["created_at"]),
        first_event_at=as_opt_utc(row["first_event_at"]),
        revoked_at=as_opt_utc(row["revoked_at"]),
    )


class PgConnectionRepository(BaseRepository):
    """Async SQLAlchemy persistence for inbound connections."""

    async def append(self, record: ConnectionRecord) -> None:
        """Store one minted connection. Re-storing the same one is a no-op."""
        values: dict[str, object] = {
            "id": record.id,
            "tenant_id": record.tenant_id,
            "provider": record.provider,
            "status": record.status.value,
            "inbound_token_hash": record.inbound_token_hash,
            "fingerprint": record.fingerprint,
            "label": record.label,
            "signing_secret_ciphertext": record.signing_secret_ciphertext,
            "signing_secret_nonce": record.signing_secret_nonce,
            "created_by": record.created_by,
            "created_at": record.created_at,
            "first_event_at": record.first_event_at,
            "revoked_at": record.revoked_at,
        }
        async with self._sessions.begin() as session:
            await session.execute(
                upsert_stmt(session, connection_table, values, ["tenant_id", "id"])
            )

    async def resolve_by_token_hash(self, token_hash: str) -> ConnectionRecord | None:
        """Resolve a live connection's token hash to its record.

        DELIBERATELY NOT tenant-scoped: this is the lookup that establishes the tenant
        for an inbound delivery, so there is nothing to scope by yet. The safety comes
        from the hash being 190 bits of our own randomness and from the globally-unique
        constraint on the column — a hash resolves to one connection or to nobody.

        A revoked connection resolves to nobody. The URL is the credential, and there
        is no grace period on a credential.
        """
        stmt = select(connection_table).where(
            connection_table.c.inbound_token_hash == token_hash,
            connection_table.c.revoked_at.is_(None),
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().one_or_none()
        return None if row is None else _load(row)

    async def list_for_tenant(self, tenant_id: TenantId) -> Sequence[ConnectionRecord]:
        """Every connection the tenant has made, revoked ones included.

        A revoked connection stays listed on purpose: one that silently vanished
        reads as "was I breached?" rather than "I revoked that".
        """
        stmt = require_tenant(
            select(connection_table).order_by(connection_table.c.created_at),
            tenant_id,
            connection_table,
        )
        async with self._sessions() as session:
            rows = (await session.execute(stmt)).mappings().all()
        return [_load(row) for row in rows]

    async def mark_received(self, tenant_id: TenantId, connection_id: str, *, at: datetime) -> None:
        """Record that a verified delivery arrived, promoting PENDING to ACTIVE.

        Only the FIRST event moves the timestamp. It answers "is this wired up", and a
        value that advanced on every delivery would answer "when did one last arrive"
        instead — a different question, and the one `first_event_at` is not.
        """
        stmt = require_tenant(
            update(connection_table).where(
                connection_table.c.id == connection_id,
                connection_table.c.first_event_at.is_(None),
            ),
            tenant_id,
            connection_table,
        ).values(first_event_at=at, status=ConnectionStatus.ACTIVE.value)
        async with self._sessions.begin() as session:
            await session.execute(stmt)

    async def set_signing_secret(
        self, tenant_id: TenantId, connection_id: str, *, ciphertext: str, nonce: str
    ) -> None:
        """Store the provider's signing secret, sealed, after the customer pastes it."""
        stmt = require_tenant(
            update(connection_table).where(connection_table.c.id == connection_id),
            tenant_id,
            connection_table,
        ).values(signing_secret_ciphertext=ciphertext, signing_secret_nonce=nonce)
        async with self._sessions.begin() as session:
            await session.execute(stmt)

    async def revoke(
        self, tenant_id: TenantId, connection_id: str, *, revoked_at: datetime
    ) -> None:
        """Revoke one of the tenant's own connections.

        Scoped, unlike the resolve path: without the tenant predicate any caller could
        kill any other tenant's connection by guessing an id.
        """
        stmt = require_tenant(
            update(connection_table).where(connection_table.c.id == connection_id),
            tenant_id,
            connection_table,
        ).values(revoked_at=revoked_at, status=ConnectionStatus.REVOKED.value)
        async with self._sessions.begin() as session:
            await session.execute(stmt)


__all__ = ["PgConnectionRepository"]
