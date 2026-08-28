"""Proxying Neon Auth so its cookies are first-party.

Neon Auth lives on its own hostname. If the browser talked to it directly, every
session cookie would be third-party — which Safari blocks outright and Chrome is
in the middle of killing. So the console talks to ``/api/auth/*`` on its own
origin and we forward.

The details that actually matter are all about cookies:

* the upstream ``Set-Cookie`` carries a ``Domain`` for the Neon host. Forwarded
  verbatim, the browser rejects it as a domain mismatch and the user cannot log
  in — with no error anywhere. The attribute must be stripped so the cookie
  defaults to our own host.
* several cookies can come back at once (session plus CSRF), and a naive
  header-dict copy keeps only the last one.
* our own ``X-API-Key`` must never be forwarded upstream; it is a valuemaxx
  credential and Neon has no business seeing it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from valuemaxx.api.auth_proxy import mount_auth_proxy

if TYPE_CHECKING:
    import httpx

UPSTREAM = "https://ep-test.neonauth.example.com/neondb/auth"


class _Client(Protocol):
    def post(
        self,
        url: str,
        *,
        json: object | None = ...,
        headers: dict[str, str] | None = ...,
    ) -> httpx.Response: ...
    def get(self, url: str, *, headers: dict[str, str] | None = ...) -> httpx.Response: ...


class _FakeUpstream:
    """Records what the proxy sent, and replies with whatever the test wants."""

    def __init__(
        self,
        status: int = 200,
        body: bytes = b'{"ok":true}',
        set_cookies: tuple[str, ...] = (),
    ) -> None:
        self.status = status
        self.body = body
        self.set_cookies = set_cookies
        self.seen_url: str | None = None
        self.seen_method: str | None = None
        self.seen_headers: dict[str, str] = {}
        self.seen_body: bytes = b""

    async def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes
    ) -> tuple[int, dict[str, str], tuple[str, ...], bytes]:
        self.seen_method = method
        self.seen_url = url
        self.seen_headers = headers
        self.seen_body = body
        return (self.status, {"content-type": "application/json"}, self.set_cookies, self.body)


def _app(upstream: _FakeUpstream) -> _Client:
    app = FastAPI()
    mount_auth_proxy(app, upstream_base=UPSTREAM, send=upstream)
    return cast("_Client", TestClient(app))


def test_path_and_query_reach_the_upstream() -> None:
    up = _FakeUpstream()
    _app(up).post("/api/auth/sign-in/email", json={"email": "a@b.dev"})

    assert up.seen_url == f"{UPSTREAM}/sign-in/email"
    assert up.seen_method == "POST"
    assert b"a@b.dev" in up.seen_body


def test_set_cookie_domain_is_stripped() -> None:
    """The upstream's Domain would be rejected as a mismatch and lose the session."""
    up = _FakeUpstream(
        set_cookies=(
            "better-auth.session_token=abc; Domain=ep-test.neonauth.example.com;"
            " Path=/; HttpOnly; Secure; SameSite=Lax",
        )
    )
    response = _app(up).post("/api/auth/sign-in/email", json={})

    cookie = response.headers["set-cookie"]
    assert "domain=" not in cookie.lower()
    assert "better-auth.session_token=abc" in cookie
    # the security attributes must survive the rewrite
    assert "HttpOnly" in cookie
    assert "Secure" in cookie


def test_every_set_cookie_survives() -> None:
    """Session and CSRF arrive together; keeping only the last one breaks login."""
    up = _FakeUpstream(
        set_cookies=(
            "better-auth.session_token=abc; Path=/; HttpOnly",
            "better-auth.csrf=xyz; Path=/; HttpOnly",
        )
    )
    response = _app(up).post("/api/auth/sign-in/email", json={})

    raw = response.headers.get_list("set-cookie")
    assert len(raw) == 2
    assert any("session_token=abc" in c for c in raw)
    assert any("csrf=xyz" in c for c in raw)


def test_request_cookies_are_forwarded() -> None:
    up = _FakeUpstream()
    _app(up).get("/api/auth/get-session", headers={"cookie": "better-auth.session_token=live"})

    assert "better-auth.session_token=live" in up.seen_headers.get("cookie", "")


def test_our_api_key_is_never_forwarded() -> None:
    """X-API-Key is a valuemaxx credential. Neon has no business seeing it."""
    up = _FakeUpstream()
    _app(up).post("/api/auth/sign-in/email", json={}, headers={"x-api-key": "vmx_secret"})

    forwarded = {k.lower(): v for k, v in up.seen_headers.items()}
    assert "x-api-key" not in forwarded
    assert "vmx_secret" not in "".join(forwarded.values())


def test_upstream_status_is_preserved() -> None:
    up = _FakeUpstream(status=401, body=b'{"error":"bad credentials"}')
    response = _app(up).post("/api/auth/sign-in/email", json={})

    assert response.status_code == 401
    assert response.json()["error"] == "bad credentials"


@pytest.mark.parametrize("path", ["../../etc/passwd", "..%2F..%2Fadmin"])
def test_traversal_in_the_path_cannot_escape_the_auth_base(path: str) -> None:
    """A proxy that lets the caller pick the upstream path is an SSRF."""
    up = _FakeUpstream()
    _app(up).post(f"/api/auth/{path}", json={})

    assert up.seen_url is None or up.seen_url.startswith(UPSTREAM)


# ---- the OAuth return -----------------------------------------------------------------
#
# Neon Auth's social flow does NOT come back with a session cookie. It comes back to
# the callback URL with a one-time verifier in the query string, and the session only
# exists once that verifier is presented to `get-session` THROUGH this proxy, carrying
# the session-challenge cookie the sign-in call set on our origin.
#
# Both halves have to survive the hop. Found live: the provider said yes, the browser
# came back, and the user was shown sign-in again with no error anywhere.


def test_the_oauth_verifier_reaches_the_upstream() -> None:
    """Dropped here, the exchange cannot happen and sign-in silently fails."""
    up = _FakeUpstream()
    _app(up).get("/api/auth/get-session?neon_auth_session_verifier=tok-123")

    assert up.seen_url == f"{UPSTREAM}/get-session?neon_auth_session_verifier=tok-123"


def test_the_session_challenge_cookie_reaches_the_upstream() -> None:
    """The upstream refuses the exchange without it: SESSION_CHALLENGE_COOKIE_NOT_FOUND."""
    up = _FakeUpstream()
    _app(up).get(
        "/api/auth/get-session?neon_auth_session_verifier=tok-123",
        headers={"cookie": "__Secure-neon-auth.session_challenge=chal-abc"},
    )

    assert "chal-abc" in up.seen_headers.get("cookie", "")


def test_the_session_cookie_from_the_exchange_is_returned_first_party() -> None:
    """The exchange's Set-Cookie is the whole point: it is what makes the Neon
    session a cookie on OUR origin."""
    up = _FakeUpstream(
        set_cookies=(
            "better-auth.session_token=live; Domain=ep-test.neonauth.example.com;"
            " Path=/; HttpOnly; Secure; SameSite=Lax",
        )
    )
    response = _app(up).get("/api/auth/get-session?neon_auth_session_verifier=tok-123")

    cookies = [v for k, v in response.headers.raw if k.lower() == b"set-cookie"]
    assert cookies, "the exchange returned no cookie, so no session is established"
    assert b"Domain=" not in cookies[0]
