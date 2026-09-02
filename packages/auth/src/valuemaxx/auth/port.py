"""The authentication seams.

The API surface depends on this protocol, never on a concrete verifier, so the
identity provider is swappable without touching a route (AGENTS.md §3.4). Today
there are two implementations: the Neon adapter and a fixture for local work.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from valuemaxx.core.ids import TenantId
    from valuemaxx.domain.auth import Principal


class SessionVerifier(Protocol):
    """Resolves an opaque session token into a principal, or into nothing."""

    async def verify(self, token: str) -> Principal | None:
        """Return the principal this token authenticates, or ``None``."""
        ...


class IngestKeyDirectory(Protocol):
    """Resolves an ISSUED ingest key to the tenant that owns it.

    Separate from the configured key map because the two have different lifetimes:
    configured keys come from the environment and are known at boot, while issued
    keys are minted by a user in the console and must resolve on the very next
    request. Both must work — a self-hosted deployment has only the first, and a
    hosted account has only the second.

    The implementation hashes the key; the caller never handles hashing, so there is
    exactly one place that decides how a key becomes a lookup value.
    """

    async def tenant_for(self, key: str, /) -> TenantId | None:
        """Return the owning tenant, or ``None`` if the key is unknown or revoked."""
        ...


__all__ = ["IngestKeyDirectory", "SessionVerifier"]
