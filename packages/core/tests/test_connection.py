"""The stored half of a third-party connection. No token, no secret material."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from valuemaxx.core import TenantId
from valuemaxx.domain.connection import ConnectionRecord, ConnectionStatus

AT = datetime(2026, 8, 29, tzinfo=UTC)


def _record(**over: object) -> ConnectionRecord:
    base: dict[str, object] = {
        "tenant_id": TenantId(uuid4()),
        "id": "conn-1",
        "provider": "stripe",
        "status": ConnectionStatus.PENDING,
        "inbound_token_hash": "a" * 64,
        "fingerprint": "whk_7f3a",
        "created_by": "user-1",
        "created_at": AT,
    }
    return ConnectionRecord.model_validate(base | over)


def test_a_connection_stores_a_hash_never_the_token() -> None:
    record = _record()
    assert not hasattr(record, "inbound_token")
    assert record.inbound_token_hash == "a" * 64


def test_a_token_hash_must_be_a_sha256_hex_digest() -> None:
    with pytest.raises(ValidationError):
        _record(inbound_token_hash="not-a-hash")


def test_a_connection_becomes_active_only_once_something_verified_arrives() -> None:
    """Pending means we minted a URL. Active means the provider actually used it."""
    pending = _record()
    assert pending.is_receiving is False

    active = _record(status=ConnectionStatus.ACTIVE, first_event_at=AT)
    assert active.is_receiving is True


def test_an_active_connection_must_have_seen_an_event() -> None:
    """Otherwise 'active' is a claim about a webhook nobody has proven is wired."""
    with pytest.raises(ValidationError):
        _record(status=ConnectionStatus.ACTIVE)


def test_a_revoked_connection_stops_receiving_even_if_it_saw_events() -> None:
    revoked = _record(status=ConnectionStatus.REVOKED, first_event_at=AT, revoked_at=AT)
    assert revoked.is_receiving is False
