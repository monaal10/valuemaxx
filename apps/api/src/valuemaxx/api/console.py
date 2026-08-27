"""Serve the console SPA alongside the API, on one origin.

One origin is the point. The console, the capability routes and the auth proxy all
live under ``app.<domain>``, which is what makes the session cookie first-party and
means the browser never has to think about CORS.

The console uses history routing, so a hard refresh on ``/onboarding`` asks the
server for a path that is not a file. The answer is ``index.html`` — but only for
requests that plausibly want a page. A blanket catch-all is the trap here: done
carelessly it answers capability POSTs with HTML and a 200, which is a far worse
failure than a 404 because everything looks like it is working.

So the fallback is a 404 HANDLER rather than a catch-all route. That distinction
matters: a catch-all `GET /{path}` claims every path in the routing table, so a
POST to an unknown capability comes back 405 "method not allowed" — which tells an
API consumer the resource exists and they used the wrong verb. As a 404 handler it
only ever runs when nothing matched, and it can look at the method before deciding
whether the caller wanted a page or an endpoint.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.status import HTTP_404_NOT_FOUND

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi import FastAPI
    from starlette.requests import Request

# A request for something with one of these suffixes wants a file. If it is
# missing, say so: answering a missing .js with index.html produces "unexpected
# token '<'" in the console, which tells the reader nothing about what happened.
_ASSET_SUFFIXES = (
    ".js",
    ".mjs",
    ".css",
    ".map",
    ".json",
    ".ico",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".webp",
    ".avif",
    ".woff",
    ".woff2",
    ".ttf",
    ".txt",
    ".webmanifest",
)


def mount_console(app: FastAPI, *, dist: Path) -> None:
    """Mount the built console at ``/``, with an SPA history fallback.

    A missing or unbuilt ``dist`` is a no-op rather than an error: a backend run
    for tests or local API work has no console build, and refusing to start over
    a missing frontend would be an unhelpful coupling.

    Args:
        app: the app to mount on. Call this LAST — the fallback must lose to every
            real route.
        dist: the Vite build output directory.
    """
    index = dist / "index.html"
    if not index.is_file():
        return

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="console-assets")

    async def spa_fallback(request: Request, _exc: Exception) -> Response:
        """Answer an unmatched GET with the shell; leave everything else a 404."""
        if request.method != "GET":
            # A POST that matched nothing is a missing capability, not a page.
            return JSONResponse({"detail": "Not Found"}, status_code=HTTP_404_NOT_FOUND)
        if request.url.path.endswith(_ASSET_SUFFIXES):
            # It named a file type and missed the static mount, so it is genuinely
            # absent. Returning index.html here yields "unexpected token '<'" in
            # the browser console, which tells the reader nothing.
            return Response(status_code=HTTP_404_NOT_FOUND)
        return FileResponse(index)

    app.add_exception_handler(HTTP_404_NOT_FOUND, spa_fallback)


__all__ = ["mount_console"]
