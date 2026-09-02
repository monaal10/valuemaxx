"""PgProviderKeyRepository — a customer's encrypted provider keys.

The repository never sees plaintext; it stores what the secret box produced. What
these tests pin is the shape around that: one live key per provider, saving a
replacement rather than accumulating rows a resolver would have to choose between,
and hard tenant scoping on every path including the resolve.

Unlike ingest keys, resolving here IS tenant-scoped — the tenant is already known
from the request, and a lookup that ignored it would let one tenant spend another's
provider quota.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from _store_helpers import make_tenant
from valuemaxx.domain.provider_key import ProviderCredential
from valuemaxx.store.repositories.provider_key import PgProviderKeyRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from valuemaxx.core.ids import TenantId

_NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


def _credential(
    tenant: TenantId, *, provider: str = "anthropic", cipher: str = "c1", ident: str = "pk_1"
) -> ProviderCredential:
    return ProviderCredential(
        tenant_id=tenant,
        id=ident,
        provider=provider,
        ciphertext=cipher,
        nonce="n1",
        last_four="1234",
        created_at=_NOW,
    )


@pytest.mark.asyncio
async def test_a_saved_key_can_be_resolved(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    tenant = make_tenant()
    repo = PgProviderKeyRepository(sessionmaker)
    await repo.save(_credential(tenant))

    found = await repo.active_for(tenant, "anthropic")

    assert found is not None
    assert found.ciphertext == "c1"


@pytest.mark.asyncio
async def test_saving_again_replaces_rather_than_accumulates(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """ "Update my OpenAI key" must leave one key, not two. Two would force the
    resolver to choose, and whichever it chose would be a coin flip."""
    tenant = make_tenant()
    repo = PgProviderKeyRepository(sessionmaker)
    await repo.save(_credential(tenant, cipher="old", ident="pk_old"))
    await repo.save(_credential(tenant, cipher="new", ident="pk_new"))

    listed = await repo.list_for_tenant(tenant)
    found = await repo.active_for(tenant, "anthropic")

    assert len(listed) == 1
    assert found is not None
    assert found.ciphertext == "new"


@pytest.mark.asyncio
async def test_one_tenant_never_resolves_anothers_key(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """Not merely a privacy leak: an unscoped resolve would spend another tenant's
    provider quota and put their spend on our bill for it."""
    mine, theirs = make_tenant(), make_tenant()
    repo = PgProviderKeyRepository(sessionmaker)
    await repo.save(_credential(theirs))

    assert await repo.active_for(mine, "anthropic") is None


@pytest.mark.asyncio
async def test_keys_for_different_providers_coexist(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    tenant = make_tenant()
    repo = PgProviderKeyRepository(sessionmaker)
    await repo.save(_credential(tenant, provider="anthropic", ident="pk_a"))
    await repo.save(_credential(tenant, provider="openai", ident="pk_o"))

    listed = await repo.list_for_tenant(tenant)

    assert sorted(record.provider for record in listed) == ["anthropic", "openai"]


@pytest.mark.asyncio
async def test_a_revoked_key_stops_resolving_but_stays_listed(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """It stays listed so the console can show it is gone. A key that silently
    vanished reads as "was I hacked?" rather than "I removed that"."""
    tenant = make_tenant()
    repo = PgProviderKeyRepository(sessionmaker)
    await repo.save(_credential(tenant))

    await repo.revoke(tenant, "anthropic", revoked_at=_NOW + timedelta(minutes=1))

    assert await repo.active_for(tenant, "anthropic") is None
    assert [record.is_active for record in await repo.list_for_tenant(tenant)] == [False]


@pytest.mark.asyncio
async def test_revoking_is_scoped_to_the_owning_tenant(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    owner, attacker = make_tenant(), make_tenant()
    repo = PgProviderKeyRepository(sessionmaker)
    await repo.save(_credential(owner))

    await repo.revoke(attacker, "anthropic", revoked_at=_NOW)

    assert await repo.active_for(owner, "anthropic") is not None


@pytest.mark.asyncio
async def test_saving_over_a_revoked_key_brings_it_back(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """Pasting a new key after revoking one must work — otherwise a user who
    revoked by mistake is locked out of that provider forever."""
    tenant = make_tenant()
    repo = PgProviderKeyRepository(sessionmaker)
    await repo.save(_credential(tenant))
    await repo.revoke(tenant, "anthropic", revoked_at=_NOW)

    await repo.save(_credential(tenant, cipher="fresh", ident="pk_2"))

    found = await repo.active_for(tenant, "anthropic")
    assert found is not None
    assert found.ciphertext == "fresh"
