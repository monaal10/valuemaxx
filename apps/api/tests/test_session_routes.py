"""A console session authenticates a real route, end to end.

The unit tests around ``PrincipalResolver`` prove the decision logic. This proves the
wiring: a browser holding only a session cookie — no ``X-API-Key`` at all — reaches a
projected capability, and the tenant it acts on comes from the session rather than
from the body it sent.

That last part is the whole point. The body here deliberately claims a different
tenant than the session owns; the response must come back scoped to the session's
tenant, because the projection overrides the body with the authenticated principal.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol, cast
from uuid import UUID

from _api_helpers import list_notes_capability
from fastapi.testclient import TestClient
from valuemaxx.api.app import build_app
from valuemaxx.auth.neon import NeonAuthSessionVerifier, SessionRow
from valuemaxx.capabilities import Registry

if TYPE_CHECKING:
    import httpx
    from valuemaxx.domain.auth import Principal


class _HttpClient(Protocol):
    """A typed view of the pyright-opaque starlette TestClient.

    Declared locally rather than shared, matching ``test_mcp_route``: the helper's
    copy is private to that module and importing it trips ``reportPrivateUsage``.
    """

    def post(
        self,
        url: str,
        *,
        json: object | None = ...,
        headers: dict[str, str] | None = ...,
    ) -> httpx.Response: ...


SESSION_TENANT = UUID("00000000-0000-4000-8000-00000000beef")
# The name Neon's Better Auth actually sets, read off a real sign-up response.
# The value is `<token>.<signature>`; only the token reaches the session table, so
# the fixture signs it here to keep that stripping under test at the route level.
COOKIE = "__Secure-neon-auth.session_token"
SIGNATURE = ".0bkxBptVFfxnn8%2BiWWjZQcOLUgqXc%2FuE0X30SPWdYZI%3D"
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


class _StubVerifier:
    """Knows one live token, bound to one organization."""

    async def verify(self, token: str) -> Principal | None:
        if token != "sess_live":
            return None
        row = SessionRow.model_validate(
            {
                "token": token,
                "expires_at": NOW + timedelta(days=1),
                "user_id": "usr_abc123",
                "email": "engineer@acme.dev",
                "display_name": None,
                "organization_id": SESSION_TENANT,
            }
        )

        async def fetch(_: str) -> SessionRow | None:
            return row

        return await NeonAuthSessionVerifier(fetch_session=fetch, now=lambda: NOW).verify(token)


def _client(session: str | None = None, **kw: object) -> _HttpClient:
    """A client, optionally already holding a session cookie.

    Cookies are set on the client rather than per-request: starlette deprecated the
    per-request form because its persistence semantics are ambiguous.
    """
    registry = Registry()
    registry.register(list_notes_capability())
    app = build_app(
        registry,
        api_keys=cast("dict[str, str]", kw.get("api_keys", {"key-a": "tenant-a"})),
        webhook_secret=b"unused",
        session_verifier=_StubVerifier(),
    )
    return cast(
        "_HttpClient", TestClient(app, cookies={COOKIE: session + SIGNATURE} if session else None)
    )


def test_session_cookie_alone_authenticates_a_route() -> None:
    client = _client(session="sess_live")

    response = client.post("/list_notes", json={"tenant_id": "whatever-the-body-says"})

    assert response.status_code == 200
    assert response.json()["tenant_id"] == str(SESSION_TENANT)


def test_body_cannot_override_the_session_tenant() -> None:
    """The body claims tenant-a; the session owns another. The session wins."""
    client = _client(session="sess_live")

    response = client.post("/list_notes", json={"tenant_id": "tenant-a"})

    assert response.status_code == 200
    assert response.json()["tenant_id"] == str(SESSION_TENANT)
    # tenant-a's rows must not leak to a session that does not own them.
    assert response.json()["notes"] == []


def test_forged_session_cookie_is_a_401() -> None:
    client = _client(session="sess_forged")

    response = client.post("/list_notes", json={"tenant_id": "tenant-a"})

    assert response.status_code == 401


def test_api_key_still_works_alongside_sessions() -> None:
    """Adding session auth must not break the gateway and the SDKs."""
    client = _client()

    response = client.post(
        "/list_notes", json={"tenant_id": "ignored"}, headers={"x-api-key": "key-a"}
    )

    assert response.status_code == 200
    assert response.json()["tenant_id"] == "tenant-a"
    assert response.json()["notes"] == ["a-secret-note"]


def test_an_explicit_key_beats_a_stale_cookie_through_the_route() -> None:
    client = _client(session="sess_live")

    response = client.post(
        "/list_notes",
        json={"tenant_id": "ignored"},
        headers={"x-api-key": "key-a"},
    )

    assert response.json()["tenant_id"] == "tenant-a"


def test_no_credential_is_still_a_401() -> None:
    client = _client()

    response = client.post("/list_notes", json={"tenant_id": "tenant-a"})

    assert response.status_code == 401
