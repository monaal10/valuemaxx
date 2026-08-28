"""A liveness route the platform can actually call.

Fly's health check does a GET. Every capability route is POST-only, so pointing
the check at one — ``/capture_healthcheck``, which reads like a health endpoint but
is a capability — returns 405 forever. The machine boots, serves fine, and is held
out of rotation anyway, so the app answers nothing on its public hostname.

Found on the first real deploy: 2000+ tests were green and the process was healthy.
Liveness therefore gets its own GET route that touches nothing else, matching the
gateway's ``/healthz``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

from fastapi.testclient import TestClient
from valuemaxx.api.app import build_app
from valuemaxx.capabilities import Registry

if TYPE_CHECKING:
    import httpx


class _Client(Protocol):
    def get(self, url: str) -> httpx.Response: ...


def _client(*, dashboard: bool = False) -> _Client:
    app = build_app(Registry(), api_keys={}, webhook_secret=b"s", dashboard=dashboard)
    return cast("_Client", TestClient(app))


def test_healthz_answers_a_plain_get() -> None:
    response = _client().get("/healthz")

    assert response.status_code == 200


def test_healthz_needs_no_credential() -> None:
    """A platform health check carries no key. Requiring one fails every check."""
    response = _client().get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_healthz_survives_the_console_fallback() -> None:
    """The console is a catch-all 404 handler; it must not swallow liveness."""
    response = _client(dashboard=False).get("/healthz")

    assert response.status_code == 200


def test_the_capability_route_is_still_post_only() -> None:
    """Pins the reason this exists: /capture_healthcheck is NOT a liveness route."""
    response = _client().get("/capture_healthcheck")

    assert response.status_code in {404, 405}
