"""Proxy Neon Auth under our own origin so its cookies are first-party.

Neon Auth runs on its own hostname. If the console called it directly, every
session cookie would be third-party — Safari blocks those outright and Chrome is
part-way through removing them — so sign-in would fail for a large share of users
with no error to point at. The console therefore calls ``/api/auth/*`` on its own
origin and this forwards.

Three things here are load-bearing:

**The upstream path is derived, never supplied.** The caller controls only the
suffix, and it is rebuilt from normalised segments before being appended to the
configured base. A proxy that lets a caller name the destination is an SSRF, and
this one sits inside the network perimeter.

**``Set-Cookie`` has its ``Domain`` stripped.** The upstream sets cookies for the
Neon host; forwarded verbatim the browser rejects them as a domain mismatch, and
the failure is silent — the user simply never gets logged in.

**Our own credentials never travel upstream.** ``X-API-Key`` is a valuemaxx
ingest credential; Neon has no business receiving it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request, Response

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import FastAPI

    # (method, url, headers, body) -> (status, headers, set_cookies, body)
    UpstreamSend = Callable[
        [str, str, dict[str, str], bytes],
        Awaitable[tuple[int, dict[str, str], tuple[str, ...], bytes]],
    ]

# Hop-by-hop headers, plus the ones that describe OUR connection rather than the
# forwarded request. Sending `host` upstream makes it route to the wrong vhost;
# sending `content-length` after any body change makes it hang.
_STRIP_REQUEST = frozenset(
    {
        "host",
        "content-length",
        "connection",
        "keep-alive",
        "transfer-encoding",
        "upgrade",
        "te",
        "trailer",
        "proxy-authorization",
        "proxy-authenticate",
        # ours, never theirs
        "x-api-key",
        "x-valuemaxx-ingest-key",
    }
)

_STRIP_RESPONSE = frozenset(
    {
        "content-length",
        "connection",
        "keep-alive",
        "transfer-encoding",
        "upgrade",
        "set-cookie",  # handled separately, one header per cookie
    }
)


def _safe_suffix(raw: str) -> str | None:
    """Normalise a caller-supplied path suffix, or refuse it.

    Returns ``None`` when the path tries to climb out of the auth base. Refusing
    is the only correct answer: silently clamping a traversal to the base would
    turn a probe into a successful, ordinary-looking request.
    """
    segments: list[str] = []
    for segment in raw.split("/"):
        if segment in {"", "."}:
            continue
        if segment == "..":
            return None
        if "\\" in segment or "\x00" in segment:
            return None
        segments.append(segment)
    return "/".join(segments)


def _strip_cookie_domain(cookie: str) -> str:
    """Drop the ``Domain`` attribute so the cookie belongs to our host.

    Every other attribute — ``HttpOnly``, ``Secure``, ``SameSite``, ``Max-Age``,
    ``Path`` — is preserved exactly. Dropping one of those to make the cookie
    "work" would be trading a login bug for a security one.
    """
    kept = [part for part in cookie.split(";") if not part.strip().lower().startswith("domain=")]
    return ";".join(kept)


def mount_auth_proxy(app: FastAPI, *, upstream_base: str, send: UpstreamSend) -> None:
    """Mount ``/api/auth/{path}`` as a first-party proxy to ``upstream_base``.

    Args:
        app: the FastAPI app to mount on.
        upstream_base: the Neon Auth base URL, e.g. ``https://…/neondb/auth``.
        send: performs the upstream call. Injected so the proxy's cookie and
            header handling is testable without a network.
    """
    base = upstream_base.rstrip("/")

    async def proxy(path: str, request: Request) -> Response:
        suffix = _safe_suffix(path)
        if suffix is None:
            return Response(status_code=400, content=b'{"error":"bad_path"}')

        url = f"{base}/{suffix}" if suffix else base
        if request.url.query:
            url = f"{url}?{request.url.query}"

        headers = {
            key: value
            for key, value in request.headers.items()
            if key.lower() not in _STRIP_REQUEST
        }

        status, upstream_headers, set_cookies, body = await send(
            request.method, url, headers, await request.body()
        )

        response = Response(
            content=body,
            status_code=status,
            headers={
                key: value
                for key, value in upstream_headers.items()
                if key.lower() not in _STRIP_RESPONSE
            },
        )
        # One header per cookie: a dict would keep only the last, and sign-in
        # returns the session and the CSRF cookie together.
        for cookie in set_cookies:
            response.raw_headers.append(
                (b"set-cookie", _strip_cookie_domain(cookie).encode("latin-1"))
            )
        return response

    # Registered explicitly rather than by decorator: a decorated inner function
    # reads as unreferenced to a strict type checker, which is how the rest of
    # this app mounts its routes too.
    app.add_api_route(
        "/api/auth/{path:path}",
        proxy,
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    )


__all__ = ["mount_auth_proxy"]
