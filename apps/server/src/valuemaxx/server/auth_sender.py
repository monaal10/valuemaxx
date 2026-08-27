"""The HTTP transport behind the ``/api/auth/*`` proxy.

Separated from :mod:`valuemaxx.api.auth_proxy` so the proxy's cookie and header
handling stays testable without a network — the proxy takes this as an argument and
never imports it.

``Set-Cookie`` is pulled out as a tuple rather than left in the header mapping,
because a mapping keeps only the last value and an auth response routinely sets
several cookies at once. Collapsing them would silently drop the session.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    UpstreamSend = Callable[
        [str, str, dict[str, str], bytes],
        Awaitable[tuple[int, dict[str, str], tuple[str, ...], bytes]],
    ]


def httpx_auth_sender(*, timeout_seconds: float = 15.0) -> UpstreamSend:
    """Build the sender the auth proxy forwards through."""

    async def send(
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes,
    ) -> tuple[int, dict[str, str], tuple[str, ...], bytes]:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            # A redirect from the identity provider is meaningful to the browser —
            # an OAuth hop, a post-sign-in landing. Following it here would swallow
            # the Location and return the wrong page's body.
            follow_redirects=False,
        ) as client:
            response = await client.request(method, url, headers=headers, content=body)
        return (
            response.status_code,
            dict(response.headers),
            tuple(response.headers.get_list("set-cookie")),
            response.content,
        )

    return send


__all__ = ["httpx_auth_sender"]
