"""Serving the console SPA next to the API.

The console uses history routing, so a hard refresh on /onboarding asks the server
for a file that does not exist. The server must answer with index.html and let the
client router work out what to render.

The danger in that is a catch-all: done carelessly it swallows the capability
routes and the auth proxy, and every API call starts returning HTML with a 200 —
which is far harder to debug than a 404 would have been.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from valuemaxx.api.console import mount_console

if TYPE_CHECKING:
    from pathlib import Path

    import httpx


class _Client(Protocol):
    def get(self, url: str) -> httpx.Response: ...
    def post(self, url: str, *, json: object | None = ...) -> httpx.Response: ...


async def _run_metric() -> dict[str, str]:
    """A stand-in capability, so the tests can prove the fallback does not eat it."""
    return {"kind": "capability"}


@pytest.fixture
def built(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>console</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return dist


def _client(dist: Path) -> _Client:
    app = FastAPI()
    app.add_api_route("/run_metric", _run_metric, methods=["POST"])
    mount_console(app, dist=dist)
    return cast("_Client", TestClient(app))


def test_root_serves_the_shell(built: Path) -> None:
    response = _client(built).get("/")

    assert response.status_code == 200
    assert "console" in response.text


def test_a_client_route_falls_back_to_the_shell(built: Path) -> None:
    """A hard refresh on /onboarding must not 404."""
    response = _client(built).get("/onboarding")

    assert response.status_code == 200
    assert "console" in response.text


def test_real_assets_are_served_as_themselves(built: Path) -> None:
    response = _client(built).get("/assets/app.js")

    assert response.status_code == 200
    assert "console.log(1)" in response.text


def test_the_fallback_does_not_swallow_capability_routes(built: Path) -> None:
    """The failure this exists to prevent: every API call quietly returning HTML."""
    response = _client(built).post("/run_metric", json={})

    assert response.status_code == 200
    assert response.json() == {"kind": "capability"}


def test_an_unknown_api_path_still_404s_rather_than_returning_html(built: Path) -> None:
    """A missing capability must look missing, not like a page."""
    response = _client(built).post("/no_such_capability", json={})

    assert response.status_code == 404
    assert "<!doctype html>" not in response.text.lower()


def test_a_missing_asset_404s_rather_than_serving_the_shell(built: Path) -> None:
    """Returning index.html for a missing .js gives a syntax error, not a clue."""
    response = _client(built).get("/assets/does-not-exist.js")

    assert response.status_code == 404


def test_mounting_without_a_build_is_a_no_op(tmp_path: Path) -> None:
    """A dev backend with no console built must still start and serve its API."""
    app = FastAPI()
    app.add_api_route("/run_metric", _run_metric, methods=["POST"])
    mount_console(app, dist=tmp_path / "absent")
    client = cast("_Client", TestClient(app))

    assert client.post("/run_metric", json={}).status_code == 200
    assert client.get("/").status_code == 404


# ---- the legacy dashboard must not shadow the console -------------------------------


def test_the_local_dashboard_is_not_mounted_when_a_console_is_served() -> None:
    """`mount_dashboard` claims GET /, and the console is a 404 handler, so it never
    gets a turn. A signed-in user landed on the self-hosted dashboard — a different
    product, reading a different credential — instead of the console.

    Found by walking the flow in a browser, not by reading the code: both mounts
    are individually correct and the collision is only visible at the route table.
    """
    from fastapi.testclient import TestClient
    from valuemaxx.api.app import build_app
    from valuemaxx.capabilities import Registry

    app = build_app(Registry(), api_keys={}, webhook_secret=b"s", dashboard=False)
    client = cast("_Client", TestClient(app))

    assert client.get("/").status_code == 404


def test_the_local_dashboard_is_still_served_by_default() -> None:
    """A self-hosted backend with no console still gets `valuemaxx view`."""
    from fastapi.testclient import TestClient
    from valuemaxx.api.app import build_app
    from valuemaxx.capabilities import Registry

    client = cast("_Client", TestClient(build_app(Registry(), api_keys={}, webhook_secret=b"s")))

    assert client.get("/").status_code == 200


def test_a_deliberate_404_keeps_its_reason(built: Path) -> None:
    """The fallback fires on ANY HTTPException(404), matched route or not.

    Without this, a handler answering "this feature is not configured" had its reason
    replaced by a bare "Not Found", and an API caller could not tell an absent route
    from a disabled one. That is exactly how a working endpoint looked broken in
    production: the route matched, the handler ran, and its answer was overwritten.
    """
    app = FastAPI()

    async def configured_off() -> dict[str, str]:
        raise HTTPException(status_code=404, detail="eval running is not configured")

    app.post("/configured_off")(configured_off)
    mount_console(app, dist=built)
    client = cast("_Client", TestClient(app))
    response = client.post("/configured_off", json={})

    assert response.status_code == 404
    assert response.json()["detail"] == "eval running is not configured"


def test_an_unmatched_post_still_gets_a_bare_404(built: Path) -> None:
    """A POST that matched nothing is a missing capability, not a page."""
    app = FastAPI()
    mount_console(app, dist=built)
    client = cast("_Client", TestClient(app))
    response = client.post("/nothing_here", json={})

    assert response.status_code == 404
    assert response.json()["detail"] == "Not Found"
