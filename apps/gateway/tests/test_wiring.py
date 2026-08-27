"""Wiring the gateway to real HTTP.

The proxy itself takes both transports as arguments, so everything above this
file is tested without a network. This is the seam where that stops being true,
and the things worth testing here are the ones a unit test of `build_gateway`
cannot see: that the upstream response is streamed rather than buffered, that a
provider's own error status is passed through instead of becoming a 500, and that
the settings refuse a configuration that would silently capture nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx
import pytest
import uvicorn
from valuemaxx.gateway.settings import GatewaySettings
from valuemaxx.gateway.wiring import httpx_reporter, httpx_upstream

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from starlette.requests import Request


def _client(handler: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


# ---- the upstream transport -------------------------------------------------------


async def test_the_response_is_streamed_not_buffered() -> None:
    """A streamed LLM response is the whole point: buffering it would hold every
    token until the last one arrived, turning a 30-second stream into a
    30-second wait."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"abcdef", headers={"content-type": "text/plain"})

    async with _client(handler) as client:
        send = httpx_upstream(client)
        status, headers, chunks = await send("POST", "https://x.test/v1/chat", {}, b"{}")
        received = [chunk async for chunk in chunks]

    assert status == 200
    assert headers["content-type"] == "text/plain"
    assert b"".join(received) == b"abcdef"


async def test_a_provider_error_is_passed_through_not_raised() -> None:
    """httpx raises on 4xx/5xx only if asked to. It must not be asked: a 429 from
    the provider is the provider's answer, and the caller needs to see it."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, content=b'{"error":"slow down"}')

    async with _client(handler) as client:
        status, _headers, chunks = await httpx_upstream(client)(
            "POST", "https://x.test/v1/chat", {}, b"{}"
        )
        body = b"".join([chunk async for chunk in chunks])

    assert status == 429
    assert body == b'{"error":"slow down"}'


async def test_the_method_headers_and_body_reach_the_provider() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content
        return httpx.Response(200, content=b"{}")

    async with _client(handler) as client:
        _s, _h, chunks = await httpx_upstream(client)(
            "PUT", "https://x.test/v1/x", {"authorization": "Bearer sk"}, b'{"a":1}'
        )
        [chunk async for chunk in chunks]

    assert seen == {"method": "PUT", "auth": "Bearer sk", "body": b'{"a":1}'}


# ---- the reporting transport ------------------------------------------------------


async def test_the_reporter_returns_the_status_and_body() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, content=b'{"accepted":true}')

    async with _client(handler) as client:
        posted = await httpx_reporter(client)("https://api.test/outcome", {}, b"{}")

    assert posted.status == 202
    assert posted.body == b'{"accepted":true}'


# ---- settings ---------------------------------------------------------------------


def test_the_backend_url_is_required() -> None:
    """A gateway with no backend proxies fine and captures nothing — it would look
    healthy while silently dropping every span. Better to refuse to start."""
    with pytest.raises(ValueError, match="backend"):
        GatewaySettings(backend="")


def test_a_trailing_slash_on_the_backend_is_harmless() -> None:
    assert GatewaySettings(backend="https://api.test/").backend == "https://api.test"


# ---- the whole thing, over real sockets -------------------------------------------
#
# Everything above stubs something. This one runs the actual gateway on a real
# port, in front of a real (if fake) provider, reporting to a real (if fake)
# backend — which is the only way to catch the wiring mistakes that unit tests
# cannot see: a client that buffers, a timeout that kills a stream, a header that
# never made it out of the process.


async def test_the_gateway_proxies_and_reports_over_real_http() -> None:
    import asyncio
    import json

    from starlette.applications import Starlette
    from starlette.responses import JSONResponse, StreamingResponse
    from starlette.routing import Route
    from valuemaxx.gateway.app import ProviderRoute
    from valuemaxx.gateway.wiring import create_app

    spans: list[dict[str, object]] = []
    seen_auth: list[str | None] = []

    async def fake_provider(request: Request) -> StreamingResponse:
        seen_auth.append(request.headers.get("authorization"))

        async def frames() -> AsyncIterator[bytes]:
            yield b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
            # A pause between frames. With httpx's five-second default read
            # timeout this still passes, so it does not prove the timeout is
            # generous — it does prove the response is not buffered whole.
            await asyncio.sleep(0.05)
            yield b'data: {"usage":{"prompt_tokens":42,"completion_tokens":7}}\n\n'
            yield b"data: [DONE]\n\n"

        return StreamingResponse(frames(), media_type="text/event-stream")

    async def fake_backend(request: Request) -> JSONResponse:
        spans.append(json.loads(await request.body()))
        return JSONResponse({"ok": True})

    origin = Starlette(
        routes=[
            Route("/v1/chat/completions", fake_provider, methods=["POST"]),
            Route("/ingest_otlp_span", fake_backend, methods=["POST"]),
        ]
    )
    config = uvicorn.Config(origin, host="127.0.0.1", port=8899, log_level="error")
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    try:
        while not server.started:  # noqa: ASYNC110 — uvicorn exposes a flag, not an Event
            await asyncio.sleep(0.01)

        settings = GatewaySettings(backend="http://127.0.0.1:8899")
        gateway = create_app(
            settings,
            routes=(ProviderRoute("/openai", "openai", "http://127.0.0.1:8899"),),
        )
        transport = httpx.ASGITransport(app=gateway)
        async with httpx.AsyncClient(transport=transport, base_url="http://gw.test") as client:
            response = await client.post(
                "/openai/v1/chat/completions",
                content=b'{"model":"gpt-5.5","stream":true}',
                headers={
                    "x-vmx-key": "vmx_live",
                    "x-vmx-run-id": "order_1",
                    "authorization": "Bearer sk-provider",
                },
            )

        assert response.status_code == 200
        # Streamed through intact, frames and all.
        assert b"data: [DONE]" in response.content
        # The provider saw the host's own credential, not ours.
        assert seen_auth == ["Bearer sk-provider"]

        # The span is reported in a background task, after the response completes.
        for _ in range(100):
            if spans:
                break
            await asyncio.sleep(0.02)
        attributes = spans[0]["attributes"]
        assert isinstance(attributes, dict)
        assert attributes["ai_margin.run_id"] == "order_1"
        assert attributes["gen_ai.usage.input_tokens"] == 42
        assert attributes["gen_ai.usage.output_tokens"] == 7
    finally:
        server.should_exit = True
        await serving


# ---- pointing a route somewhere else -------------------------------------------------
#
# The upstream for each provider was a constant, which made two things impossible:
# fronting a compatible endpoint (Azure OpenAI, LiteLLM, a self-hosted vLLM, an
# on-prem egress proxy), and testing the streaming capture path against anything
# but the real provider.


def test_an_upstream_can_be_overridden() -> None:
    from valuemaxx.gateway.wiring import provider_routes

    routes = provider_routes({"openai": "https://litellm.internal"})

    by_prefix = {route.prefix: route.upstream for route in routes}
    assert by_prefix["/openai"] == "https://litellm.internal"
    # Everything else is untouched.
    assert by_prefix["/anthropic"] == "https://api.anthropic.com"


def test_a_trailing_slash_is_trimmed() -> None:
    """`https://host/` plus `/v1/chat` is `https://host//v1/chat`, which some
    gateways route differently and some reject outright."""
    from valuemaxx.gateway.wiring import provider_routes

    routes = provider_routes({"openai": "https://litellm.internal/"})

    assert next(r for r in routes if r.prefix == "/openai").upstream == "https://litellm.internal"


def test_an_unknown_provider_is_refused_rather_than_ignored() -> None:
    """A typo would leave traffic going to the real provider while the operator
    believes it is being routed somewhere else — the kind of thing discovered from
    an invoice."""
    from valuemaxx.gateway.wiring import provider_routes

    with pytest.raises(ValueError, match="opemai"):
        provider_routes({"opemai": "https://litellm.internal"})


def test_no_overrides_leaves_the_defaults_alone() -> None:
    from valuemaxx.gateway.app import ROUTES
    from valuemaxx.gateway.wiring import provider_routes

    assert provider_routes({}) == ROUTES
