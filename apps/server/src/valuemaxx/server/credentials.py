"""Credential capabilities, bound to storage at startup.

The registry is built — and the routes projected from it — before the store opens,
because importing this app must not touch a database. So these capabilities are
registered against a holder whose repositories the lifespan fills in, the same shape
the capture and metrics runtimes already use.

An unbound call raises rather than silently doing nothing. A save that quietly
succeeded without storing anything is the worst outcome available here: the user
sees "saved", pastes their key away, and nothing ever works.
"""

from __future__ import annotations

from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING

from anyio.to_thread import run_sync
from valuemaxx.auth.acquisition import build_record_acquisition
from valuemaxx.auth.capabilities import (
    build_issue_ingest_key,
    build_list_provider_keys,
    build_revoke_provider_key,
    build_save_provider_key,
)
from valuemaxx.auth.keys import hash_ingest_key
from valuemaxx.auth.secrets import SecretBox

if TYPE_CHECKING:
    from collections.abc import Sequence

    from valuemaxx.capabilities import Registry
    from valuemaxx.core.acquisition import AcquisitionRecord
    from valuemaxx.core.ids import TenantId
    from valuemaxx.domain.ingest_key import IngestKeyRecord
    from valuemaxx.domain.provider_key import ProviderCredential
    from valuemaxx.server.store_bridge import StoreBridge


class CredentialRuntime:
    """Storage for the credential capabilities, bound when the store opens."""

    def __init__(self) -> None:
        self._bridge: StoreBridge | None = None

    def bind(self, bridge: StoreBridge) -> None:
        """Attach the store. Called once, from the ASGI lifespan."""
        self._bridge = bridge

    # -- the injected callables the capabilities were built over ---------------------
    #
    # Each hops through the store bridge's portal, because these repositories are
    # async and bound to the portal's loop, while a capability handler is sync.

    def write_acquisition(self, record: AcquisitionRecord) -> None:
        """Persist campaign provenance through the store's owning event loop."""
        bridge = self._require()
        bridge.portal.call(bridge.acquisition.append, record)

    def write_ingest_key(self, record: IngestKeyRecord) -> None:
        bridge = self._require()
        bridge.portal.call(bridge.ingest_keys.append, record)

    def save_provider_key(self, credential: ProviderCredential) -> None:
        bridge = self._require()
        bridge.portal.call(bridge.provider_keys.save, credential)

    def list_provider_keys(self, tenant_id: TenantId) -> Sequence[ProviderCredential]:
        bridge = self._require()
        return bridge.portal.call(bridge.provider_keys.list_for_tenant, tenant_id)

    def revoke_provider_key(self, tenant_id: TenantId, provider: str, revoked_at: datetime) -> None:
        bridge = self._require()
        bridge.portal.call(
            partial(bridge.provider_keys.revoke, tenant_id, provider, revoked_at=revoked_at)
        )

    def active_provider_key(self, tenant_id: TenantId, provider: str) -> ProviderCredential | None:
        bridge = self._require()
        return bridge.portal.call(bridge.provider_keys.active_for, tenant_id, provider)

    async def tenant_for(self, key: str, /) -> TenantId | None:
        """The :class:`~valuemaxx.auth.port.IngestKeyDirectory` implementation.

        Routed through the portal like everything else here, and this was got wrong
        once: an earlier version awaited the repository directly on the request
        loop, reasoning that the portal would serialise ingest. asyncpg connections
        are bound to the loop that created them, so every call failed with
        ``cannot perform operation: another operation is in progress`` — and only
        against Postgres. The unit suite runs on SQLite, where it worked fine.

        ``run_sync`` keeps the blocking portal call off the request loop, so the
        server still handles other requests while this one waits.
        """
        bridge = self._require()
        key_hash = hash_ingest_key(key)
        return await run_sync(
            lambda: bridge.portal.call(bridge.ingest_keys.tenant_for_hash, key_hash)
        )

    # -- guards ----------------------------------------------------------------------

    def _require(self) -> StoreBridge:
        if self._bridge is None:
            msg = "credential storage is not bound yet (the app has not started)"
            raise RuntimeError(msg)
        return self._bridge


def register_credential_capabilities(
    registry: Registry,
    runtime: CredentialRuntime,
    *,
    gateway_url: str,
    secrets_key: str,
) -> None:
    """Register the credential capabilities over ``runtime``.

    Provider-key capabilities are registered only when a master key is configured.
    Encrypting with a default would be the same as not encrypting at all, and a
    deployment without one should not offer to hold customer credentials it cannot
    protect — better a missing route than a false promise.
    """
    registry.register(
        build_issue_ingest_key(
            write=runtime.write_ingest_key,
            now=_utc_now,
            gateway_url=gateway_url,
        )
    )
    registry.register(build_record_acquisition(write=runtime.write_acquisition, now=_utc_now))
    if not secrets_key:
        return
    box = SecretBox(secrets_key)
    registry.register(
        build_save_provider_key(save=runtime.save_provider_key, box=box, now=_utc_now)
    )
    registry.register(build_list_provider_keys(list_keys=runtime.list_provider_keys))
    registry.register(build_revoke_provider_key(revoke=runtime.revoke_provider_key, now=_utc_now))


def _utc_now() -> datetime:
    return datetime.now(UTC)


__all__ = ["CredentialRuntime", "register_credential_capabilities"]
