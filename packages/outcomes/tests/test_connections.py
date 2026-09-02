"""Minting an inbound connection, and resolving one from a presented token."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from valuemaxx.core import TenantId
from valuemaxx.domain.connection import ConnectionStatus
from valuemaxx.outcomes.connections import (
    INBOUND_PREFIX,
    MintedConnection,
    hash_inbound_token,
    inbound_url,
    mint_connection,
)

TENANT = TenantId(uuid4())
AT = datetime(2026, 8, 29, tzinfo=UTC)


def _mint() -> MintedConnection:
    return mint_connection(tenant_id=TENANT, provider="stripe", created_by="user-1", now=lambda: AT)


def test_minting_returns_the_token_once_and_stores_only_its_hash() -> None:
    minted = _mint()
    assert minted.token.startswith(INBOUND_PREFIX)
    assert minted.record.inbound_token_hash == hash_inbound_token(minted.token)
    assert minted.token not in minted.record.model_dump_json()


def test_a_new_connection_is_pending_because_nothing_has_arrived_on_it() -> None:
    """Minting a URL says nothing about whether the customer pasted it anywhere."""
    assert _mint().record.status is ConnectionStatus.PENDING


def test_two_connections_never_share_a_token() -> None:
    assert _mint().token != _mint().token


def test_the_id_is_derived_from_the_hash_so_it_cannot_be_paired_with_another() -> None:
    minted = _mint()
    assert minted.record.id.endswith(minted.record.inbound_token_hash[:24])


def test_hashing_a_hostile_token_misses_rather_than_raising() -> None:
    assert len(hash_inbound_token("'; drop table --")) == 64


def test_the_url_carries_the_token_and_nothing_about_the_tenant() -> None:
    """A URL a customer pastes into Stripe should not leak who they are."""
    minted = _mint()
    url = inbound_url("https://gw.valuemaxx.dev", minted.token)
    assert url == f"https://gw.valuemaxx.dev/v1/in/{minted.token}"
    assert str(TENANT) not in url


@pytest.mark.parametrize("origin", ["https://gw.valuemaxx.dev/", "https://gw.valuemaxx.dev"])
def test_a_trailing_slash_on_the_origin_does_not_double_up(origin: str) -> None:
    minted = _mint()
    assert inbound_url(origin, minted.token).count("//") == 1
