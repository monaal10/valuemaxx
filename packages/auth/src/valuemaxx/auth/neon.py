"""Resolving a Neon Managed Better Auth session into a :class:`Principal`.

Neon owns credentials, email verification and OAuth. What it does NOT own is the
session store: Neon's own documentation is explicit that *your* database is the
single source of truth for authentication data, so the session and user rows land in
our Postgres alongside everything else.

That is why this verifier is a table read and not an HTTP call to an identity
service. It costs one query on the request path, it works from Python with no Node
runtime, and it keeps the trust boundary somewhere we can test.

The database access itself is injected (``fetch_session``) rather than imported, so
the decision logic here is unit-testable without a database and the storage adapter
stays behind the store port (AGENTS.md §3.4).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import field_validator
from valuemaxx.core.base import StrictModel
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.auth import Principal, PrincipalKind

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    SessionRowFetcher = Callable[[str], Awaitable["SessionRow | None"]]
    NowFn = Callable[[], datetime]


class SessionRow(StrictModel):
    """One row of the session/user/membership join, as stored by Better Auth.

    This is an ADAPTER type, deliberately not a domain type: it mirrors a third
    party's table shape, which may change under us. Nothing outside this module
    should depend on it — the domain gets a :class:`Principal` or nothing.
    """

    token: str
    expires_at: datetime
    user_id: str
    email: str | None
    display_name: str | None
    organization_id: UUID | None
    """The membership that decides the tenant. ``None`` for a user who has signed
    up but not yet joined or created an organization."""

    @field_validator("expires_at")
    @classmethod
    def _expiry_must_be_tz_aware(cls, value: datetime) -> datetime:
        """Reject a naive expiry rather than guess which timezone it meant.

        Comparing a naive expiry against an aware ``now`` raises at best and silently
        compares wall-clock times at worst — which, for a session deadline, means
        honouring an expired session for up to a day depending on the server's zone.
        """
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("session expires_at must be tz-aware")
        return value


class NeonAuthSessionVerifier:
    """Turns a session token into a principal, or into nothing.

    Every failure path returns ``None``. There is deliberately no variant that
    returns a principal with a defaulted or invented tenant: a session we cannot
    place in exactly one organization is a session we refuse.
    """

    def __init__(self, *, fetch_session: SessionRowFetcher, now: NowFn) -> None:
        self._fetch_session = fetch_session
        self._now = now

    async def verify(self, token: str) -> Principal | None:
        """Resolve ``token`` to a principal, or ``None`` if it is not a live session."""
        candidate = token.strip()
        if not candidate:
            # An absent or blank cookie is the common case for anonymous traffic.
            # Short-circuit so it never becomes a database round trip — otherwise
            # every unauthenticated request pays for a query that cannot match.
            return None

        row = await self._fetch_session(candidate)
        if row is None:
            return None

        # Closed against the caller: a session whose deadline is exactly now has
        # passed. A grace period here would be a silent extension of every session.
        if row.expires_at <= self._now():
            return None

        if row.organization_id is None:
            # Signed up, not yet in an organization. There is no tenant to act for,
            # and minting one here would hand a half-onboarded user a private account
            # that the console would immediately start writing into.
            return None

        return Principal(
            tenant_id=TenantId(row.organization_id),
            subject=row.user_id,
            kind=PrincipalKind.SESSION,
            email=row.email,
            display_name=row.display_name,
            expires_at=row.expires_at,
        )


__all__ = ["NeonAuthSessionVerifier", "SessionRow"]
