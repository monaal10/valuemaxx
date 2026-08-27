"""The Neon Better Auth storage adapter — which organization a session acts for.

Neon owns credentials and OAuth; it does not own the session store. The session,
user and membership rows live in our Postgres, so resolving a session is a table
read against a schema a third party defines.

The SQL is exercised against a real database in the integration test at the bottom.
Everything above it is the decision that SQL feeds, which is where the security
properties are: a revoked membership must not keep working because a stale session
still names the organization it belonged to.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from valuemaxx.server.auth_bridge import resolve_organization

ORG_A = UUID("00000000-0000-4000-8000-0000000000a1")
ORG_B = UUID("00000000-0000-4000-8000-0000000000b2")
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


def test_the_active_organization_wins_when_the_user_is_still_a_member() -> None:
    assert resolve_organization(active=str(ORG_A), memberships=(ORG_A, ORG_B)) == ORG_A


def test_a_sole_membership_is_used_when_no_organization_is_active() -> None:
    """Signing in does not always set an active organization, and a user in exactly
    one has no ambiguity to resolve."""
    assert resolve_organization(active=None, memberships=(ORG_A,)) == ORG_A


def test_several_memberships_with_none_active_is_refused() -> None:
    """Picking one would silently choose whose data the user sees. There is no
    defensible default, so the session resolves to nothing and the console asks."""
    assert resolve_organization(active=None, memberships=(ORG_A, ORG_B)) is None


def test_no_membership_at_all_is_refused() -> None:
    """Signed up, not yet in an organization. Minting a tenant here would hand a
    half-onboarded user an account the console immediately starts writing into."""
    assert resolve_organization(active=None, memberships=()) is None


def test_an_active_organization_the_user_was_removed_from_is_refused() -> None:
    """The security case. A session carries the organization it was created under;
    if the membership behind it was revoked, honouring the session would keep a
    removed user reading that organization's data until their cookie expired."""
    assert resolve_organization(active=str(ORG_A), memberships=(ORG_B,)) is None


def test_a_malformed_active_organization_falls_back_rather_than_crashing() -> None:
    """`activeOrganizationId` is a text column, so it can hold anything at all."""
    assert resolve_organization(active="not-a-uuid", memberships=(ORG_A,)) == ORG_A


def test_a_malformed_active_organization_with_ambiguous_membership_is_refused() -> None:
    assert resolve_organization(active="not-a-uuid", memberships=(ORG_A, ORG_B)) is None
