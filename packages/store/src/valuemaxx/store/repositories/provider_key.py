"""PgProviderKeyRepository — persistence for a customer's encrypted provider keys.

The repository never sees plaintext: it stores what the secret box produced and
hands it back sealed. Decryption happens at the moment of use, in the process making
the provider call, and nowhere else.

Every path here is tenant-scoped, including the resolve. That differs from ingest
keys — where the resolve is how the tenant is discovered — and the reason is that
here the tenant is already known from the request. An unscoped lookup would not
merely leak: it would spend another tenant's provider quota and bill them for it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from sqlalchemy import select, update
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.provider_key import ProviderCredential
from valuemaxx.store.mappers import as_opt_utc, as_utc
from valuemaxx.store.repositories._base import BaseRepository, as_row, upsert_stmt
from valuemaxx.store.tables import provider_key as provider_key_table
from valuemaxx.store.tenant_guard import require_tenant

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime
    from uuid import UUID


class PgProviderKeyRepository(BaseRepository):
    """Async SQLAlchemy persistence for stored provider credentials."""

    async def save(self, credential: ProviderCredential) -> None:
        """Store a key, replacing any existing one for the same provider.

        Conflict is on ``(tenant_id, provider)``, not on the id: "update my OpenAI
        key" must leave one key, not two. Two would force the resolver to choose
        between them, and whichever it chose would be a coin flip.

        ``revoked_at`` is written as part of the upsert, so saving over a revoked
        key brings that provider back to life — otherwise a user who revoked by
        mistake would be locked out of the provider permanently.
        """
        values: dict[str, object] = {
            "id": credential.id,
            "tenant_id": credential.tenant_id,
            "provider": credential.provider,
            "ciphertext": credential.ciphertext,
            "nonce": credential.nonce,
            "last_four": credential.last_four,
            "label": credential.label,
            "created_at": credential.created_at,
            "revoked_at": credential.revoked_at,
        }
        async with self._sessions.begin() as session:
            await session.execute(
                upsert_stmt(session, provider_key_table, values, ["tenant_id", "provider"])
            )

    async def active_for(self, tenant_id: TenantId, provider: str) -> ProviderCredential | None:
        """The tenant's live key for one provider, still sealed, or ``None``."""
        stmt = require_tenant(
            select(provider_key_table).where(
                provider_key_table.c.provider == provider,
                provider_key_table.c.revoked_at.is_(None),
            ),
            tenant_id,
            provider_key_table,
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().first()
        return None if row is None else _to_credential(as_row(row))

    async def list_for_tenant(self, tenant_id: TenantId) -> Sequence[ProviderCredential]:
        """Every provider key the tenant has, revoked ones included.

        Revoked keys stay listed so the console can show one is gone. A key that
        silently vanished reads as "was I hacked?" rather than "I removed that".
        """
        stmt = require_tenant(
            select(provider_key_table).order_by(provider_key_table.c.provider),
            tenant_id,
            provider_key_table,
        )
        async with self._sessions() as session:
            rows = (await session.execute(stmt)).mappings().all()
        return [_to_credential(as_row(row)) for row in rows]

    async def revoke(self, tenant_id: TenantId, provider: str, *, revoked_at: datetime) -> None:
        """Revoke the tenant's key for one provider."""
        stmt = require_tenant(
            update(provider_key_table).where(provider_key_table.c.provider == provider),
            tenant_id,
            provider_key_table,
        ).values(revoked_at=revoked_at)
        async with self._sessions.begin() as session:
            await session.execute(stmt)


def _to_credential(row: Mapping[str, object]) -> ProviderCredential:
    return ProviderCredential(
        tenant_id=TenantId(cast("UUID", row["tenant_id"])),
        id=str(row["id"]),
        provider=str(row["provider"]),
        ciphertext=str(row["ciphertext"]),
        nonce=str(row["nonce"]),
        last_four=str(row["last_four"]),
        label=str(row["label"]),
        created_at=as_utc(row["created_at"]),
        revoked_at=as_opt_utc(row["revoked_at"]),
    )


__all__ = ["PgProviderKeyRepository"]
