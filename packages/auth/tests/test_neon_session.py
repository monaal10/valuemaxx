"""Resolving a console session into a principal.

Neon Managed Better Auth owns credentials; the session rows land in OUR Postgres, so
verification here is a table read rather than a call to an identity service. That
makes the trust boundary explicit and testable: given a row, do we issue a principal?

The rules that matter are all refusals. A session that is expired, unknown, or not
bound to exactly one organization yields NO principal — never a principal with a
guessed tenant. Getting this wrong is cross-tenant data disclosure, so every branch
is asserted rather than assumed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from valuemaxx.auth.neon import NeonAuthSessionVerifier, SessionRow
from valuemaxx.domain.auth import PrincipalKind

ORG = UUID("00000000-0000-4000-8000-0000000000aa")
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


def _row(**overrides: object) -> SessionRow:
    base: dict[str, object] = {
        "token": "sess_live",
        "expires_at": NOW + timedelta(days=7),
        "user_id": "usr_abc123",
        "email": "engineer@acme.dev",
        "display_name": "An Engineer",
        "organization_id": ORG,
    }
    base.update(overrides)
    return SessionRow.model_validate(base)


def _verifier(row: SessionRow | None) -> NeonAuthSessionVerifier:
    async def fetch(token: str) -> SessionRow | None:
        return row if row is not None and row.token == token else None

    return NeonAuthSessionVerifier(fetch_session=fetch, now=lambda: NOW)


async def test_live_session_resolves_to_a_session_principal() -> None:
    principal = await _verifier(_row()).verify("sess_live")

    assert principal is not None
    assert principal.kind is PrincipalKind.SESSION
    assert principal.subject == "usr_abc123"
    assert principal.email == "engineer@acme.dev"


async def test_tenant_comes_from_the_organization_not_the_user() -> None:
    """A person is not a tenant. Two engineers at one customer share one tenant."""
    principal = await _verifier(_row()).verify("sess_live")

    assert principal is not None
    assert principal.tenant_id == ORG


async def test_unknown_token_yields_no_principal() -> None:
    assert await _verifier(_row()).verify("sess_forged") is None


async def test_expired_session_yields_no_principal() -> None:
    expired = _row(expires_at=NOW - timedelta(seconds=1))

    assert await _verifier(expired).verify("sess_live") is None


async def test_session_expiring_exactly_now_is_already_dead() -> None:
    """The boundary is closed against the caller. An expiry is a deadline, not a grace."""
    boundary = _row(expires_at=NOW)

    assert await _verifier(boundary).verify("sess_live") is None


async def test_session_with_no_organization_yields_no_principal() -> None:
    """No org means no tenant, and a principal without a tenant cannot exist.

    Inventing one — say, minting a personal tenant on the fly — would silently give
    a half-onboarded user a private account the console then writes into.
    """
    orphan = _row(organization_id=None)

    assert await _verifier(orphan).verify("sess_live") is None


async def test_empty_token_is_refused_without_a_lookup() -> None:
    """An empty cookie must never reach the database as a query."""
    looked_up: list[str] = []

    async def fetch(token: str) -> SessionRow | None:
        looked_up.append(token)
        return None

    verifier = NeonAuthSessionVerifier(fetch_session=fetch, now=lambda: NOW)

    assert await verifier.verify("") is None
    assert await verifier.verify("   ") is None
    assert looked_up == []


async def test_session_row_requires_a_tz_aware_expiry() -> None:
    """A naive expiry cannot be compared to `now` without guessing a timezone."""
    with pytest.raises(ValueError, match="tz-aware"):
        SessionRow.model_validate(
            {
                "token": "sess_live",
                "expires_at": datetime(2026, 9, 1),
                "user_id": "usr_abc123",
                "email": "engineer@acme.dev",
                "display_name": None,
                "organization_id": ORG,
            }
        )
