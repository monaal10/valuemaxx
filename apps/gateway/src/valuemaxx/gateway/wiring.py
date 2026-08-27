"""Wiring the gateway to real HTTP.

Everything above this file takes its transports as arguments, so the proxy's
behaviour — including its failure behaviour — is tested without a network. This is
the one place that talks to the outside world.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import httpx
from valuemaxx.gateway.app import ROUTES, build_gateway
from valuemaxx.gateway.report import Posted
from valuemaxx.gateway.settings import GatewaySettings

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Mapping

    from starlette.applications import Starlette
    from valuemaxx.gateway.app import ProviderRoute, UpstreamSend
    from valuemaxx.gateway.report import Send


def httpx_upstream(client: httpx.AsyncClient) -> UpstreamSend:
    """Send a request to a provider and hand back its response as it arrives.

    Streamed, never buffered. Buffering would hold every token until the last one
    arrived, turning a thirty-second stream into a thirty-second wait — which
    breaks invariant 3 as thoroughly as anything could.
    """

    async def send(
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes,
        /,
    ) -> tuple[int, Mapping[str, str], AsyncIterator[bytes]]:
        request = client.build_request(method, url, headers=dict(headers), content=body)
        # No raise_for_status: a 429 is the provider's answer to the caller, not an
        # error of ours, and turning it into an exception would replace a useful
        # response with a 500.
        response = await client.send(request, stream=True)
        return response.status_code, dict(response.headers), _drain(response)

    return send


async def _drain(response: httpx.Response) -> AsyncIterator[bytes]:
    """Yield the body as it arrives, and always release the connection."""
    try:
        async for chunk in response.aiter_bytes():
            yield chunk
    finally:
        await response.aclose()


def httpx_reporter(client: httpx.AsyncClient) -> Send:
    """Deliver one payload to the backend and report what it said."""

    async def send(url: str, headers: Mapping[str, str], body: bytes) -> Posted:
        response = await client.post(url, headers=dict(headers), content=body)
        return Posted(status=response.status_code, body=response.content)

    return send


def create_app(
    settings: GatewaySettings | None = None,
    *,
    routes: tuple[ProviderRoute, ...] = ROUTES,
) -> Starlette:
    """Build the runnable gateway.

    Two clients rather than one: the provider hop needs a long read timeout for
    streaming, while the backend hop should give up quickly — a slow backend must
    not hold a connection open behind a response the caller already has.
    """
    config = settings or GatewaySettings()

    upstream_client = httpx.AsyncClient(
        timeout=httpx.Timeout(
            connect=config.connect_timeout_seconds,
            read=config.read_timeout_seconds,
            write=config.write_timeout_seconds,
            pool=config.connect_timeout_seconds,
        ),
        follow_redirects=False,
    )
    report_client = httpx.AsyncClient(timeout=httpx.Timeout(10.0))

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await upstream_client.aclose()
            await report_client.aclose()

    return build_gateway(
        backend=config.backend,
        send_upstream=httpx_upstream(upstream_client),
        send_report=httpx_reporter(report_client),
        lifespan=lifespan,
        routes=routes,
    )


__all__ = ["create_app", "httpx_reporter", "httpx_upstream"]
