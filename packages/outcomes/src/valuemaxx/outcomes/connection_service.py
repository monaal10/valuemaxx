"""Connection operations, behind a sync port the capability surfaces can call.

The repository is async and capability handlers are sync, so the service depends on a
narrow sync protocol rather than on the store — the same split `store_bridge` already
makes for optimization.

The sealing box is injected for the same reason it is elsewhere: a service that could
reach the master key itself would put it one import away from every caller.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from valuemaxx.outcomes.connections import inbound_url, mint_connection

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime

    from valuemaxx.core.ids import TenantId
    from valuemaxx.domain.connection import ConnectionRecord


class ConnectionStore(Protocol):
    """The sync slice of connection persistence a capability handler needs."""

    def append(self, record: ConnectionRecord) -> None: ...
    def list_for_tenant(self, tenant_id: TenantId) -> Sequence[ConnectionRecord]: ...
    def set_signing_secret(
        self, tenant_id: TenantId, connection_id: str, *, ciphertext: str, nonce: str
    ) -> None: ...
    def revoke(self, tenant_id: TenantId, connection_id: str, *, revoked_at: datetime) -> None: ...


class SecretSealer(Protocol):
    def __call__(self, plaintext: str) -> tuple[str, str]: ...


class ConnectionNotWiredError(RuntimeError):
    """Connection capabilities were registered but never given a runtime."""


class ConnectionService:
    """Create, list, secure and revoke inbound connections."""

    def __init__(
        self,
        *,
        store: ConnectionStore,
        seal: SecretSealer,
        origin: str,
        now: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._seal = seal
        self._origin = origin
        self._now = now

    def create(
        self, *, tenant_id: TenantId, provider: str, created_by: str, label: str = ""
    ) -> tuple[ConnectionRecord, str]:
        """Mint a connection and return it with the URL to paste into the provider.

        The URL is returned ONCE. Only the token's hash is stored, so it cannot be
        shown again — a customer who loses it revokes and mints another, which is the
        same contract an ingest key has.
        """
        minted = mint_connection(
            tenant_id=tenant_id,
            provider=provider,
            created_by=created_by,
            now=self._now,
            label=label,
        )
        self._store.append(minted.record)
        return minted.record, inbound_url(self._origin, minted.token)

    def list(self, *, tenant_id: TenantId) -> Sequence[ConnectionRecord]:
        return self._store.list_for_tenant(tenant_id)

    def set_signing_secret(self, *, tenant_id: TenantId, connection_id: str, secret: str) -> None:
        """Seal and store the provider's own signing secret."""
        ciphertext, nonce = self._seal(secret)
        self._store.set_signing_secret(tenant_id, connection_id, ciphertext=ciphertext, nonce=nonce)

    def revoke(self, *, tenant_id: TenantId, connection_id: str) -> None:
        self._store.revoke(tenant_id, connection_id, revoked_at=self._now())


__all__ = ["ConnectionNotWiredError", "ConnectionService", "ConnectionStore", "SecretSealer"]
