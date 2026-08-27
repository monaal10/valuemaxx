"""The session-verification seam.

The API surface depends on this protocol, never on a concrete verifier, so the
identity provider is swappable without touching a route (AGENTS.md §3.4). Today
there are two implementations: the Neon adapter and a fixture for local work.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from valuemaxx.core.auth import Principal


class SessionVerifier(Protocol):
    """Resolves an opaque session token into a principal, or into nothing."""

    async def verify(self, token: str) -> Principal | None:
        """Return the principal this token authenticates, or ``None``."""
        ...


__all__ = ["SessionVerifier"]
