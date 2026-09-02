"""PgIngestKeyRepository — the stored half of an issued ingest key.

This repo breaks the tenant-scoping rule every other repo follows, deliberately and
in exactly one place: resolving a key to its tenant is how a request learns which
tenant it belongs to, so the lookup cannot already know. Every other method here is
tenant-scoped as usual, and the tests below pin that asymmetry so it stays a
decision rather than becoming an oversight.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from _store_helpers import make_tenant
from valuemaxx.domain.ingest_key import IngestKeyRecord
from valuemaxx.store.repositories.ingest_key import PgIngestKeyRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from valuemaxx.core.ids import TenantId

_NOW = datetime(2026, 6, 27, 12, 0, tzinfo=UTC)


def _record(tenant: TenantId, *, key_hash: str = "a" * 64, ident: str = "ik_1") -> IngestKeyRecord:
    return IngestKeyRecord(
        tenant_id=tenant,
        id=ident,
        key_hash=key_hash,
        fingerprint=key_hash[:8],
        created_at=_NOW,
    )


@pytest.mark.asyncio
async def test_an_issued_key_resolves_to_its_tenant(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    tenant = make_tenant()
    repo = PgIngestKeyRepository(sessionmaker)
    await repo.append(_record(tenant))

    assert await repo.tenant_for_hash("a" * 64) == tenant


@pytest.mark.asyncio
async def test_an_unknown_hash_resolves_to_nothing(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgIngestKeyRepository(sessionmaker)

    assert await repo.tenant_for_hash("b" * 64) is None


@pytest.mark.asyncio
async def test_a_revoked_key_stops_resolving(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """There is no grace period on a credential. Revoking is the whole feature."""
    tenant = make_tenant()
    repo = PgIngestKeyRepository(sessionmaker)
    await repo.append(_record(tenant))

    await repo.revoke(tenant, "ik_1", revoked_at=_NOW + timedelta(minutes=1))

    assert await repo.tenant_for_hash("a" * 64) is None


@pytest.mark.asyncio
async def test_revoking_is_scoped_to_the_owning_tenant(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """One tenant must not be able to revoke another's key by guessing its id."""
    owner, attacker = make_tenant(), make_tenant()
    repo = PgIngestKeyRepository(sessionmaker)
    await repo.append(_record(owner))

    await repo.revoke(attacker, "ik_1", revoked_at=_NOW)

    assert await repo.tenant_for_hash("a" * 64) == owner


@pytest.mark.asyncio
async def test_listing_a_tenants_keys_never_shows_another_tenants(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    mine, theirs = make_tenant(), make_tenant()
    repo = PgIngestKeyRepository(sessionmaker)
    await repo.append(_record(mine, key_hash="c" * 64, ident="ik_mine"))
    await repo.append(_record(theirs, key_hash="d" * 64, ident="ik_theirs"))

    listed = await repo.list_for_tenant(mine)

    assert [record.id for record in listed] == ["ik_mine"]


@pytest.mark.asyncio
async def test_listing_includes_revoked_keys(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """The console shows a revoked key so a user can see it is gone. A key that
    silently vanishes reads as "was I hacked?" rather than "I revoked that"."""
    tenant = make_tenant()
    repo = PgIngestKeyRepository(sessionmaker)
    await repo.append(_record(tenant))
    await repo.revoke(tenant, "ik_1", revoked_at=_NOW)

    listed = await repo.list_for_tenant(tenant)

    assert [record.is_active for record in listed] == [False]


@pytest.mark.asyncio
async def test_re_appending_the_same_key_is_a_no_op(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    tenant = make_tenant()
    repo = PgIngestKeyRepository(sessionmaker)
    await repo.append(_record(tenant))
    await repo.append(_record(tenant))

    assert len(await repo.list_for_tenant(tenant)) == 1
