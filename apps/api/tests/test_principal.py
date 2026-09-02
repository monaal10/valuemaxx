"""Resolving the caller into a principal — key first, then session.

Two kinds of caller reach these routes and they authenticate differently. The
gateway and the SDKs present an ingest key; a human in the console presents a
session cookie. Both must resolve to exactly one tenant, and the resolved tenant
then overrides whatever the request body claimed (see ``valuemaxx.api.projection``).

Order matters and is deliberate: an explicit ``X-API-Key`` header wins over a
cookie. A browser can carry a stale session cookie into a request that also bears
a valid key, and silently preferring the cookie would run that call as the wrong
principal.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from valuemaxx.api.errors import AuthError
from valuemaxx.api.principal import PrincipalResolver
from valuemaxx.auth.neon import SessionRow
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.auth import PrincipalKind

TENANT = UUID("00000000-0000-4000-8000-000000000001")
OTHER_TENANT = UUID("00000000-0000-4000-8000-000000000002")
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


class _StubVerifier:
    """A session verifier that knows exactly one live token."""

    def __init__(self, token: str | None = "sess_live", org: UUID | None = OTHER_TENANT) -> None:
        self._token = token
        self._org = org

    async def verify(self, token: str):  # noqa: ANN202 — Principal | None, inferred
        if self._token is None or token != self._token:
            return None
        from valuemaxx.auth.neon import NeonAuthSessionVerifier

        row = SessionRow.model_validate(
            {
                "token": token,
                "expires_at": NOW + timedelta(days=1),
                "user_id": "usr_abc123",
                "email": "engineer@acme.dev",
                "display_name": None,
                "organization_id": self._org,
            }
        )

        async def fetch(_: str) -> SessionRow | None:
            return row

        return await NeonAuthSessionVerifier(fetch_session=fetch, now=lambda: NOW).verify(token)


def _resolver(**kw: object) -> PrincipalResolver:
    return PrincipalResolver(
        api_keys=kw.get("api_keys", {"vmx_good": str(TENANT)}),  # type: ignore[arg-type]
        session_verifier=kw.get("session_verifier", _StubVerifier()),  # type: ignore[arg-type]
        directory=kw.get("directory"),  # type: ignore[arg-type]
    )


async def test_valid_ingest_key_resolves_to_an_ingest_principal() -> None:
    principal = await _resolver().resolve(api_key="vmx_good", session_token=None)

    assert principal.kind is PrincipalKind.INGEST_KEY
    assert principal.tenant_id == TENANT
    assert principal.email is None


async def test_valid_session_cookie_resolves_to_a_session_principal() -> None:
    principal = await _resolver().resolve(api_key=None, session_token="sess_live")

    assert principal.kind is PrincipalKind.SESSION
    assert principal.tenant_id == OTHER_TENANT


async def test_explicit_key_wins_over_a_cookie() -> None:
    """A stale cookie must never shadow the credential the caller actually sent."""
    principal = await _resolver().resolve(api_key="vmx_good", session_token="sess_live")

    assert principal.kind is PrincipalKind.INGEST_KEY
    assert principal.tenant_id == TENANT


async def test_unknown_key_falls_through_to_the_session() -> None:
    principal = await _resolver().resolve(api_key="vmx_forged", session_token="sess_live")

    assert principal.kind is PrincipalKind.SESSION


async def test_no_credential_at_all_is_refused() -> None:
    with pytest.raises(AuthError):
        await _resolver().resolve(api_key=None, session_token=None)


async def test_two_bad_credentials_are_refused() -> None:
    with pytest.raises(AuthError):
        await _resolver().resolve(api_key="vmx_forged", session_token="sess_forged")


async def test_a_key_mapped_to_a_non_uuid_tenant_is_refused() -> None:
    """Misconfiguration must fail closed, not mint a principal for a bogus tenant."""
    resolver = _resolver(api_keys={"vmx_good": "not-a-uuid"})

    with pytest.raises(AuthError):
        await resolver.resolve(api_key="vmx_good", session_token=None)


async def test_session_without_an_organization_is_refused() -> None:
    resolver = _resolver(session_verifier=_StubVerifier(org=None))

    with pytest.raises(AuthError):
        await resolver.resolve(api_key=None, session_token="sess_live")


# ---- issued keys ------------------------------------------------------------------
#
# A configured key comes from the environment; an ISSUED key comes from the store,
# because the user minted it in the console during onboarding. Both must work, and
# the configured map is checked first so a self-hosted deployment keeps resolving
# with no database round trip at all.


class _StubDirectory:
    """An ingest-key directory that knows one issued key."""

    def __init__(self, known: dict[str, UUID] | None = None) -> None:
        self._known = known if known is not None else {"vmx_issued": TENANT}
        self.lookups: list[str] = []

    async def tenant_for(self, key: str):  # noqa: ANN202 — TenantId | None, inferred
        self.lookups.append(key)
        found = self._known.get(key)
        return None if found is None else TenantId(found)


async def test_an_issued_key_resolves_to_its_tenant() -> None:
    """The onboarding flow mints a key and immediately tells the user to send
    traffic with it. If it did not resolve, onboarding would appear to work and
    then silently capture nothing."""
    resolver = _resolver(directory=_StubDirectory())

    principal = await resolver.resolve(api_key="vmx_issued", session_token=None)

    assert principal.kind is PrincipalKind.INGEST_KEY
    assert principal.tenant_id == TENANT


async def test_a_configured_key_never_reaches_the_directory() -> None:
    """A self-hosted deployment configures its keys in the environment and has no
    reason to pay a database round trip on every captured span."""
    directory = _StubDirectory()
    resolver = _resolver(directory=directory)

    await resolver.resolve(api_key="vmx_good", session_token=None)

    assert directory.lookups == []


async def test_an_unknown_key_still_falls_through_to_the_session() -> None:
    resolver = _resolver(directory=_StubDirectory())

    principal = await resolver.resolve(api_key="vmx_nope", session_token="sess_live")

    assert principal.kind is PrincipalKind.SESSION


async def test_a_directory_failure_refuses_rather_than_falling_back_to_the_cookie() -> None:
    """If the store is down we cannot tell a real key from a forged one.

    Note what is NOT done: falling through to the session. A key that would resolve
    to tenant A, presented alongside a stale cookie for tenant B, would then run as
    B — which is exactly the wrong-principal hazard the key-first ordering exists to
    prevent. A 401 is recoverable; a request executed as the wrong tenant is not."""

    class _BrokenDirectory:
        async def tenant_for(self, key: str) -> None:
            raise RuntimeError("store is down")

    # A LIVE session cookie, deliberately: the point is that it does not rescue this.
    resolver = _resolver(directory=_BrokenDirectory())

    with pytest.raises(AuthError):
        await resolver.resolve(api_key="vmx_issued", session_token="sess_live")


async def test_resolve_tenant_also_sees_issued_keys() -> None:
    """The body-override path and the principal path must agree about who is
    calling; if only one knew about issued keys, a span would be written under one
    tenant and read under another."""
    resolver = _resolver(directory=_StubDirectory())

    scope = await resolver.resolve_tenant(api_key="vmx_issued", session_token=None)

    assert scope == str(TENANT)
