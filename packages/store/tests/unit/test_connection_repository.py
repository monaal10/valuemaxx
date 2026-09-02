"""PgConnectionRepository — inbound connections to third-party apps.

Like the ingest-key repo, resolution by token hash is deliberately NOT tenant-scoped:
it is how an inbound webhook learns which tenant it belongs to, so it cannot already
know. Everything else is scoped, including revocation.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from _store_helpers import make_tenant
from valuemaxx.domain.connection import ConnectionRecord, ConnectionStatus
from valuemaxx.store.repositories.connection import PgConnectionRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from valuemaxx.core.ids import TenantId

_NOW = datetime(2026, 8, 29, 12, 0, tzinfo=UTC)


def _record(
    tenant: TenantId, *, token_hash: str = "a" * 64, ident: str = "conn_1"
) -> ConnectionRecord:
    return ConnectionRecord(
        tenant_id=tenant,
        id=ident,
        provider="stripe",
        status=ConnectionStatus.PENDING,
        inbound_token_hash=token_hash,
        fingerprint="whk_…abcd",
        created_by="user-1",
        created_at=_NOW,
    )


@pytest.mark.asyncio
async def test_a_minted_connection_resolves_from_its_token_hash(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgConnectionRepository(sessionmaker)
    tenant = make_tenant()
    await repo.append(_record(tenant))

    found = await repo.resolve_by_token_hash("a" * 64)
    assert found is not None
    assert found.tenant_id == tenant
    assert found.provider == "stripe"


@pytest.mark.asyncio
async def test_a_revoked_connection_resolves_to_nobody(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """There is no grace period on a credential, and the URL is the credential."""
    repo = PgConnectionRepository(sessionmaker)
    tenant = make_tenant()
    await repo.append(_record(tenant))
    await repo.revoke(tenant, "conn_1", revoked_at=_NOW)

    assert await repo.resolve_by_token_hash("a" * 64) is None


@pytest.mark.asyncio
async def test_one_tenant_cannot_revoke_anothers_connection(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgConnectionRepository(sessionmaker)
    owner = make_tenant()
    stranger = make_tenant()
    await repo.append(_record(owner))

    await repo.revoke(stranger, "conn_1", revoked_at=_NOW)

    assert await repo.resolve_by_token_hash("a" * 64) is not None


@pytest.mark.asyncio
async def test_the_first_verified_event_is_what_makes_a_connection_active(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """Minting a URL says nothing. Only a delivery that verified proves it is wired."""
    repo = PgConnectionRepository(sessionmaker)
    tenant = make_tenant()
    await repo.append(_record(tenant))

    await repo.mark_received(tenant, "conn_1", at=_NOW)

    found = await repo.resolve_by_token_hash("a" * 64)
    assert found is not None
    assert found.status is ConnectionStatus.ACTIVE
    assert found.first_event_at == _NOW


@pytest.mark.asyncio
async def test_a_later_event_does_not_move_the_first_event_timestamp(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgConnectionRepository(sessionmaker)
    tenant = make_tenant()
    await repo.append(_record(tenant))
    await repo.mark_received(tenant, "conn_1", at=_NOW)

    later = datetime(2026, 9, 1, tzinfo=UTC)
    await repo.mark_received(tenant, "conn_1", at=later)

    found = await repo.resolve_by_token_hash("a" * 64)
    assert found is not None
    assert found.first_event_at == _NOW


@pytest.mark.asyncio
async def test_listing_shows_revoked_connections_too(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """A connection that silently vanished reads as a breach, not as a revocation."""
    repo = PgConnectionRepository(sessionmaker)
    tenant = make_tenant()
    await repo.append(_record(tenant))
    await repo.append(_record(tenant, token_hash="b" * 64, ident="conn_2"))
    await repo.revoke(tenant, "conn_2", revoked_at=_NOW)

    rows = await repo.list_for_tenant(tenant)
    assert {row.id for row in rows} == {"conn_1", "conn_2"}
