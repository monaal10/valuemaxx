"""ConnectionService — minting, sealing, listing, revoking."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from valuemaxx.core import TenantId
from valuemaxx.domain.connection import ConnectionRecord, ConnectionStatus
from valuemaxx.outcomes.connection_service import ConnectionService
from valuemaxx.outcomes.connections import hash_inbound_token

if TYPE_CHECKING:
    from collections.abc import Sequence

TENANT = TenantId(uuid4())
AT = datetime(2026, 8, 29, tzinfo=UTC)


class _Store:
    def __init__(self) -> None:
        self.rows: dict[str, ConnectionRecord] = {}
        self.sealed: dict[str, tuple[str, str]] = {}

    def append(self, record: ConnectionRecord) -> None:
        self.rows[record.id] = record

    def list_for_tenant(self, tenant_id: TenantId) -> Sequence[ConnectionRecord]:
        return [r for r in self.rows.values() if r.tenant_id == tenant_id]

    def set_signing_secret(
        self, tenant_id: TenantId, connection_id: str, *, ciphertext: str, nonce: str
    ) -> None:
        del tenant_id
        self.sealed[connection_id] = (ciphertext, nonce)

    def revoke(self, tenant_id: TenantId, connection_id: str, *, revoked_at: datetime) -> None:
        del tenant_id, revoked_at
        self.rows.pop(connection_id, None)


def _service(store: _Store) -> ConnectionService:
    return ConnectionService(
        store=store,
        # Opaque on purpose: a fake that echoed the plaintext could not fail the
        # test below, which is the one asserting plaintext never reaches the store.
        seal=lambda plaintext: (hashlib.sha256(plaintext.encode()).hexdigest(), "nonce"),
        origin="https://gw.valuemaxx.fly.dev",
        now=lambda: AT,
    )


def test_creating_returns_the_url_once_and_stores_only_the_hash() -> None:
    store = _Store()
    record, url = _service(store).create(tenant_id=TENANT, provider="stripe", created_by="u1")

    token = url.rsplit("/", 1)[-1]
    assert record.inbound_token_hash == hash_inbound_token(token)
    assert token not in record.model_dump_json()
    assert url.startswith("https://gw.valuemaxx.fly.dev/v1/in/")


def test_a_new_connection_is_pending_until_something_arrives() -> None:
    store = _Store()
    record, _ = _service(store).create(tenant_id=TENANT, provider="stripe", created_by="u1")
    assert record.status is ConnectionStatus.PENDING


def test_the_signing_secret_is_sealed_before_it_reaches_the_store() -> None:
    """The service must never hand a store a plaintext provider secret."""
    store = _Store()
    service = _service(store)
    record, _ = service.create(tenant_id=TENANT, provider="stripe", created_by="u1")

    service.set_signing_secret(tenant_id=TENANT, connection_id=record.id, secret="whsec_live")

    ciphertext, _nonce = store.sealed[record.id]
    assert ciphertext == hashlib.sha256(b"whsec_live").hexdigest()
    assert "whsec_live" not in ciphertext


def test_listing_is_scoped_to_the_asking_tenant() -> None:
    store = _Store()
    service = _service(store)
    service.create(tenant_id=TENANT, provider="stripe", created_by="u1")
    service.create(tenant_id=TenantId(uuid4()), provider="stripe", created_by="u2")

    assert len(service.list(tenant_id=TENANT)) == 1
