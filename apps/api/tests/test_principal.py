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
from valuemaxx.core.auth import PrincipalKind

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
