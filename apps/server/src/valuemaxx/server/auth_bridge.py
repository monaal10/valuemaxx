"""Reading Neon's Managed Better Auth tables — the storage half of session auth.

Neon owns credentials, email verification and OAuth. It does not own the session
store: Neon's documentation is explicit that *your* database is the source of truth
for authentication data, so the session, user and membership rows land in our
Postgres in a ``neon_auth`` schema.

That schema is a third party's, and this module is the only place that knows its
shape — camelCase identifiers, a ``text`` column holding what is logically a uuid,
and all. :class:`~valuemaxx.auth.neon.NeonAuthSessionVerifier` takes the decision
from here and never sees a column name.

The auth reads deliberately do NOT go through the store bridge. The bridge owns a
portal running an event loop of its own for sync-over-async repositories; a session
lookup happens on the request loop, on every console call, and bouncing it through
another loop would serialise console traffic behind whatever the portal is doing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from valuemaxx.auth.neon import SessionRow
from valuemaxx.store.engine import normalize_database_url

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncEngine

# One round trip. The membership list rides along as an array so a revoked
# membership can be checked without a second query on every console request.
_SESSION_SQL = text("""
    select
        s."token"                    as token,
        s."expiresAt"                as expires_at,
        s."userId"::text             as user_id,
        s."activeOrganizationId"     as active_org,
        u."email"                    as email,
        u."name"                     as display_name,
        coalesce(u."banned", false)  as banned,
        coalesce(
            array_agg(m."organizationId"::text)
                filter (where m."organizationId" is not null),
            '{}'
        )                            as memberships
    from neon_auth."session" s
    join neon_auth."user" u on u."id" = s."userId"
    left join neon_auth."member" m on m."userId" = s."userId"
    where s."token" = :token
    group by s."token", s."expiresAt", s."userId", s."activeOrganizationId",
             u."email", u."name", u."banned"
""")


def resolve_organization(*, active: str | None, memberships: Sequence[UUID]) -> UUID | None:
    """Decide which organization a session acts for, or refuse.

    Three rules, each protecting something different:

    1. **The active organization wins — but only if the membership still exists.**
       A session carries the organization it was created under. Honouring that
       without re-checking would let a user who was removed from an organization
       keep reading its data until their cookie expired.
    2. **A sole membership is used when nothing is active.** Signing in does not
       always set an active organization, and a user in exactly one has no
       ambiguity to resolve.
    3. **Anything else refuses.** With several memberships and none active, picking
       one would silently choose whose data the user sees. There is no defensible
       default, so the console asks instead.
    """
    known = tuple(memberships)
    if active:
        try:
            chosen = UUID(active)
        except ValueError:
            # A text column can hold anything. Fall through to the membership rule
            # rather than crash a request on someone else's bad data.
            chosen = None
        else:
            return chosen if chosen in known else None
    return known[0] if len(known) == 1 else None


def neon_auth_engine(database_url: str) -> AsyncEngine:
    """An engine for the auth schema, on the caller's own event loop.

    Small pool on purpose: these are short point reads on the request path, and a
    large pool here would compete with the store's for the same Postgres
    connections — Neon's free plan has few of them to give.
    """
    normalized, connect_args = normalize_database_url(database_url)
    return create_async_engine(
        normalized,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        **({"connect_args": connect_args} if connect_args else {}),
    )


def make_session_fetcher(engine: AsyncEngine):  # noqa: ANN201 — SessionRowFetcher, inferred
    """Build the ``fetch_session`` the verifier calls, over ``engine``."""

    async def fetch(token: str) -> SessionRow | None:
        async with engine.connect() as connection:
            row = (await connection.execute(_SESSION_SQL, {"token": token})).mappings().first()
        if row is None or row["banned"]:
            # A banned user's session must stop working immediately. Waiting for the
            # cookie to expire is a ban that does not take effect for a week.
            return None

        expires_at = row["expires_at"]
        if expires_at.tzinfo is None:
            # The column is timestamptz, but a driver that hands back a naive value
            # would otherwise be compared as wall-clock time against an aware now —
            # honouring an expired session for hours depending on the server zone.
            expires_at = expires_at.replace(tzinfo=UTC)

        organization = resolve_organization(
            active=row["active_org"],
            memberships=[UUID(value) for value in row["memberships"]],
        )
        return SessionRow.model_validate(
            {
                "token": row["token"],
                "expires_at": expires_at,
                "user_id": row["user_id"],
                "email": row["email"],
                "display_name": row["display_name"],
                "organization_id": organization,
            }
        )

    return fetch


def utc_now() -> datetime:
    """The injected clock for the verifier — tz-aware UTC."""
    return datetime.now(UTC)


__all__ = ["make_session_fetcher", "neon_auth_engine", "resolve_organization", "utc_now"]
