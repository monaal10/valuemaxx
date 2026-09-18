"""The proxy — an observe-only reverse proxy in front of the LLM providers.

Three invariants, in priority order. They are ordered because they conflict, and
when they do the lower number wins:

1. **Never break the caller.** Any failure in our own logic falls back to a plain
   passthrough with capture disabled. Losing a span is acceptable; losing a
   customer's request is not. This is why nearly every capture step is wrapped.
2. **Never change the request, except where the caller asked us to.** ``x-vmx-*``
   headers are stripped and everything else is forwarded verbatim. There are exactly
   two exceptions, and both are narrow. The first is an EXPERIMENT ARM: a request
   addressed to ``/x/<token>/<variant>/...`` opted into being served a candidate
   configuration, and only the three levers in :mod:`valuemaxx.gateway.config` may
   change. The second is BILLING METADATA: an OpenRouter body gains
   ``usage: {include: true}`` so the provider reports what it charged, because
   without it a caller's spend is invisible and this proxy has no reason to exist.
   That field changes nothing the model sees -- not the prompt, the model, the tools
   or the sampling -- so the completion returned is the one the caller asked for. A
   caller who set ``usage`` themselves keeps theirs. Every other request, and every
   invalid or disabled state, is forwarded byte-for-byte. Observe-only is the default.
3. **Never delay the response.** Bytes are yielded to the client as they arrive and
   the accumulator is fed on the SAME pass, so capture costs no buffering and no
   extra latency. Reporting happens after the response is complete, as a background
   task, where it cannot be in anyone's way.

Capture tees the response by folding each chunk into the accumulator as it is
forwarded: one pass, no second stream to keep alive, and no way for a slow consumer
of the capture branch to apply backpressure to the client.
"""

from __future__ import annotations

import hmac
import json
import time
import uuid
from typing import TYPE_CHECKING, NamedTuple, Protocol, cast

from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route
from valuemaxx.capture.observation import AttemptObservation
from valuemaxx.core import is_managed_placeholder
from valuemaxx.core.tokens import TokenVector
from valuemaxx.gateway.arm import read_arm_address
from valuemaxx.gateway.capture import (
    Provider,
    fold_sse_chunk,
    new_accumulator,
    observe_non_streaming,
    read_inline_cost,
    requested_stream_usage,
)
from valuemaxx.gateway.config import (
    injected_auth_header,
    parse_experiment_policy,
    prepare_request_body,
)
from valuemaxx.gateway.headers import (
    H_KEY,
    H_RUN_ID_ECHO,
    H_VARIANT,
    forwardable_headers,
    read_intent,
    with_assigned_variant,
)
from valuemaxx.gateway.report import forward_outcome, report_outcome, report_span

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Mapping
    from contextlib import AbstractAsyncContextManager

    from starlette.requests import Request
    from valuemaxx.gateway.headers import CaptureIntent
    from valuemaxx.gateway.report import Send

    Lifespan = Callable[[Starlette], AbstractAsyncContextManager[None]]


class UpstreamSend(Protocol):
    """How the proxy reaches a provider.

    A Protocol rather than a Callable alias so the response shape is named: the
    status, the response headers, and the body as an async iterator consumed
    exactly once, on the same pass that forwards it.
    """

    async def __call__(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes,
        /,
    ) -> tuple[int, Mapping[str, str], AsyncIterator[bytes]]: ...


class ProviderRoute(NamedTuple):
    prefix: str
    provider: Provider
    upstream: str


ROUTES: tuple[ProviderRoute, ...] = (
    ProviderRoute("/openai", "openai", "https://api.openai.com"),
    ProviderRoute("/deepseek", "deepseek", "https://api.deepseek.com"),
    ProviderRoute("/anthropic", "anthropic", "https://api.anthropic.com"),
    ProviderRoute("/gemini", "gemini", "https://generativelanguage.googleapis.com"),
    ProviderRoute("/openrouter", "openrouter", "https://openrouter.ai/api"),
)

# Response headers we must not copy: they describe OUR framing of the body, and
# Starlette recomputes them. Forwarding the upstream's would promise a length the
# streamed response does not have.
_STRIP_RESPONSE = frozenset(
    {
        "content-length",
        "transfer-encoding",
        "connection",
        # The body we yield is ALREADY DECODED. We strip `accept-encoding` on the
        # way up so we can read the response to count tokens, but the HTTP client
        # we forward through adds its own, so the provider compresses anyway and
        # the client transparently decodes what it hands us. Forwarding the
        # provider's `content-encoding` onto those plain bytes tells the caller to
        # gunzip JSON, and every SDK that accepts compression — which is all of
        # them — dies with a decompression error on a 200.
        "content-encoding",
    }
)


def build_gateway(
    *,
    backend: str,
    send_upstream: UpstreamSend,
    send_report: Send,
    mint_id: Callable[[], str] = lambda: str(uuid.uuid4()),
    now_ms: Callable[[], int] = lambda: int(time.monotonic() * 1000),
    lifespan: Lifespan | None = None,
    routes: tuple[ProviderRoute, ...] = ROUTES,
    experiment_policy: str | None = None,
    enforcement_enabled: bool = False,
    control_key: str = "",
) -> Starlette:
    """Build the gateway app.

    Both transports are injected so the proxy's behaviour — especially its failure
    behaviour — is testable without a network or a backend.

    ``experiment_policy`` and ``enforcement_enabled`` are the only way this gateway is
    ever allowed to change a request. Both absent means a pure proxy, which is what a
    deployment that has never configured an experiment gets.

    ``control_key`` enables ``PUT /v1/experiment_policy``, which lets the control plane
    replace the in-memory policy while the gateway runs. Without it that route is NOT
    MOUNTED AT ALL, rather than mounted and refusing: an endpoint that can change what
    a proxy forwards should not exist on a deployment that never intended to have one.

    The policy is PUSHED here rather than pulled from the backend on demand. A pull
    would put the backend on the customer's request path, which is the one thing this
    app exists to avoid — a bad backend deploy must not be able to take the gateway
    down. Pushed, the gateway keeps serving the last policy it was given even if the
    control plane is unreachable.
    """
    # Mutable so the control plane can replace it between experiments. A one-element
    # list rather than `nonlocal`, because the proxy closure reads it on every request
    # and must see the current value, not the one captured at build time.
    current_policy: list[str | None] = [experiment_policy]

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    async def set_experiment_policy(request: Request) -> JSONResponse:
        """Replace (PUT) or clear (DELETE) the arms this gateway may serve.

        The single most dangerous route in this app: it decides what the proxy is
        allowed to rewrite. Three things guard it, and none is redundant.

        1. **The route does not exist without a control key.** See ``build_gateway``.
        2. **The key is compared in constant time.** A timing oracle on a secret that
           controls request rewriting is worth closing even though it is a stretch.
        3. **The body must parse as a policy before it is accepted.** A malformed
           policy is refused with 400 rather than stored, because
           ``parse_experiment_policy`` returns ``None`` for anything it dislikes — so
           storing it unchecked would silently turn the gateway into a pure proxy and
           every arm would quietly serve the incumbent. That is the false-parity
           failure this product exists to prevent, arriving through the control plane.
        """
        presented = request.headers.get("x-valuemaxx-control-key", "")
        if not hmac.compare_digest(presented, control_key):
            return JSONResponse({"error": "forbidden"}, status_code=403)

        if request.method == "DELETE":
            current_policy[0] = experiment_policy
            return JSONResponse({"ok": True, "policy": "reverted_to_configured"})

        raw = (await request.body()).decode("utf-8", errors="replace")
        if parse_experiment_policy(raw) is None:
            return JSONResponse(
                {
                    "error": "policy did not parse; refusing to store one that would serve "
                    "every arm the incumbent"
                },
                status_code=400,
            )
        current_policy[0] = raw
        return JSONResponse({"ok": True, "policy": "accepted"})

    async def outcome(request: Request) -> Response:
        """The outcome floor.

        Most outcomes ride the request that produced them via ``x-vmx-outcome``. A
        host whose "done" moment has no adjacent LLM call — a webhook, a human
        clicking approve, a nightly settlement job — posts here instead. It is
        routed through the gateway so a host configures ONE base URL rather than
        also learning the backend's address.
        """
        key = (request.headers.get(H_KEY) or "").strip()
        if not key:
            return JSONResponse(
                {"error": "missing_key", "message": "x-vmx-key is required"},
                status_code=401,
            )
        query = f"?{request.url.query}" if request.url.query else ""
        result = await forward_outcome(
            send_report, backend, f"/outcome{query}", key, await request.body()
        )
        return Response(
            result.body,
            status_code=result.status,
            media_type="application/json",
        )

    async def proxy(request: Request) -> Response:
        # An eval runner reaches us at /x/<job_token>/<variant>/<provider path>: the arm
        # rides in the URL because a base URL is the only thing that runner can set on a
        # harness it does not own. Strip it, then route exactly as before.
        arm = read_arm_address(request.url.path)
        path = arm.rest if arm is not None else request.url.path
        route = next(
            (r for r in routes if path == r.prefix or path.startswith(f"{r.prefix}/")),
            None,
        )
        if route is None:
            return JSONResponse(
                {
                    "error": "unknown_route",
                    "message": (
                        f"No provider route matches {path}. Expected one of: "
                        + ", ".join(r.prefix for r in routes)
                    ),
                },
                status_code=404,
            )

        body = await request.body()
        suffix = path[len(route.prefix) :] or "/"
        url = f"{route.upstream}{suffix}"
        if request.url.query:
            # The query carries contract options. Dropping it silently downgraded
            # strict mode to permissive once already — found live, not in review.
            url = f"{url}?{request.url.query}"

        # PRE-FLIGHT. This parses arbitrary caller-supplied headers, so it is the
        # most likely place for a bug we have not written yet. A failure here costs
        # the span and nothing else.
        intent: CaptureIntent | None = None
        try:
            parsed = read_intent(request.headers, mint_id=mint_id)
            intent = with_assigned_variant(parsed, parsed.variants)
        except Exception:
            intent = None

        # The single point where this proxy may change what it forwards. A request that
        # addressed no arm, or whose intent could not be parsed, is forwarded verbatim:
        # if we cannot read the host's bypass flag we must not rewrite anything.
        prepared = prepare_request_body(
            provider=route.provider,
            body=body,
            job_token=arm.job_token if arm is not None else None,
            variant=arm.variant if arm is not None else None,
            policy_raw=current_policy[0],
            enforcement_enabled=enforcement_enabled,
            bypass=intent is None or intent.bypass_optimization,
        )
        body = prepared.body

        started = now_ms()
        # Deliberately NOT inside a retry. Wrapping the whole proxy path in a
        # try/catch that re-sends on any failure is tempting, but by then the first
        # attempt may already have reached the provider, so a bug in OUR code bills
        # the customer twice for one call.
        # Instead the upstream is contacted exactly once, always, and every step
        # around it degrades on its own.
        upstream_request_headers = forwardable_headers(request.headers)
        # A hosted eval runs in a sandbox holding no credentials, so the gateway
        # attaches the customer's own key on their behalf — but only for a request
        # whose job token matches the policy the key was published with. Every other
        # request, including one that merely guessed an arm-shaped path, gets nothing.
        injected = injected_auth_header(
            parse_experiment_policy(current_policy[0]),
            job_token=arm.job_token if arm is not None else None,
            provider=route.provider,
            present=upstream_request_headers.items(),
            enforcement_enabled=enforcement_enabled,
        )
        if injected is not None:
            name, value = injected
            upstream_request_headers[name] = value
        # A placeholder that was NOT replaced must not travel upstream. It authenticates
        # nothing, and sending it turns a clear "no key configured" into a provider auth
        # error the customer would read as their own key being broken.
        for header in [
            name
            for name, value in upstream_request_headers.items()
            if is_managed_placeholder(value)
        ]:
            del upstream_request_headers[header]

        status, upstream_headers, chunks = await send_upstream(
            request.method, url, upstream_request_headers, body
        )

        headers = {k: v for k, v in upstream_headers.items() if k.lower() not in _STRIP_RESPONSE}
        capture: Capture | None = None
        try:
            if intent is not None:
                # Echo the run id only when WE minted it — echoing one the host
                # supplied tells them something they already know and looks like
                # we changed it.
                if intent.run_id_was_minted:
                    headers[H_RUN_ID_ECHO] = intent.run_id
                if intent.variant:
                    headers[H_VARIANT] = intent.variant
                if intent.key:
                    content_type = upstream_headers.get("content-type") or ""
                    capture = Capture(
                        intent=intent,
                        provider=route.provider,
                        model=_read_model(body),
                        is_stream="text/event-stream" in content_type,
                        include_usage=requested_stream_usage(_as_text(body)),
                        status=status,
                        started_ms=started,
                    )
        except Exception:
            capture = None

        async def stream() -> AsyncIterator[bytes]:
            try:
                async for chunk in chunks:
                    if capture is not None:
                        # Fed on the same pass as the forward. A failure here must
                        # never interrupt the bytes the client is waiting on.
                        try:
                            capture.feed(chunk)
                        except Exception:
                            capture.disable()
                    yield chunk
            except GeneratorExit:
                # The client hung up mid-stream. Recover whatever terminal value we
                # have and flag it, rather than reporting a confident zero.
                if capture is not None:
                    capture.mark_cancelled()
                raise

        return StreamingResponse(
            stream(),
            status_code=status,
            headers=headers,
            background=BackgroundTask(_finish, capture, send_report, backend, now_ms),
        )

    http_routes = [
        Route("/healthz", healthz, methods=["GET"]),
        *(
            [Route("/v1/experiment_policy", set_experiment_policy, methods=["PUT", "DELETE"])]
            if control_key
            else []
        ),
        Route("/v1/outcome", outcome, methods=["POST"]),
        Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]),
    ]
    return Starlette(routes=http_routes, lifespan=lifespan)


class Capture:
    """Accumulates one attempt while its bytes are forwarded."""

    def __init__(
        self,
        *,
        intent: CaptureIntent,
        provider: Provider,
        model: str,
        is_stream: bool,
        include_usage: bool,
        status: int,
        started_ms: int,
    ) -> None:
        self.intent = intent
        self.provider: Provider = provider
        self.model = model
        self.is_stream = is_stream
        self.status = status
        self.started_ms = started_ms
        self._acc = new_accumulator(provider, include_usage=include_usage)
        self._carry = ""
        self._buffer = bytearray()
        self._cancelled = False
        self._enabled = True

    @property
    def enabled(self) -> bool:
        """False once capture has given up. The response is unaffected either way."""
        return self._enabled

    def disable(self) -> None:
        """Give up on this span. The response is unaffected."""
        self._enabled = False

    def feed(self, chunk: bytes) -> None:
        if not self._enabled:
            return
        if self.is_stream:
            self._carry = fold_sse_chunk(self._acc, chunk.decode("utf-8", "replace"), self._carry)
        else:
            # A non-streaming body is one JSON document; it has to be whole before
            # it means anything. LLM responses are text, not uploads.
            self._buffer.extend(chunk)

    def mark_cancelled(self) -> None:
        self._cancelled = True
        if self._enabled:
            self._acc.mark_cancelled()

    def finish(self, now_ms: Callable[[], int]) -> tuple[AttemptObservation, float | None, int]:
        """Return (observation, inline cost, latency) for reporting."""
        latency = now_ms() - self.started_ms
        if self.is_stream:
            return (
                self._acc.finalize_observation(provider=self.provider, model=self.model),
                None,
                latency,
            )

        parsed: object = None
        try:
            parsed = json.loads(bytes(self._buffer))
        except (ValueError, TypeError):
            parsed = None
        document: Mapping[str, object] = (
            cast("Mapping[str, object]", parsed) if isinstance(parsed, dict) else {}
        )
        observation = observe_non_streaming(self.provider, document, self.model)
        if observation is None:
            # A provider error usually omits usage. It must still become an attempt,
            # or the fast error-rate signal only ever sees successful traffic.
            observation = _empty_observation(self.provider, self.model, self.is_stream)
        inline = read_inline_cost(document) if self.provider == "openrouter" else None
        return observation, inline, latency


def _empty_observation(provider: Provider, model: str, is_streaming: bool) -> AttemptObservation:
    return AttemptObservation(
        provider=provider,
        model=model,
        tokens=TokenVector(
            input_uncached=0,
            cache_read=0,
            cache_write_5m=0,
            cache_write_1h=0,
            output=0,
            reasoning=0,
        ),
        is_streaming=is_streaming,
        # Zero tokens plus this flag says usage was unavailable. It does not invent
        # a confident zero, which would read as a free call.
        partial_recovered=True,
    )


async def _finish(
    capture: Capture | None,
    send_report: Send,
    backend: str,
    now_ms: Callable[[], int],
) -> None:
    """Report the attempt after the client already has its bytes.

    Everything here is swallowed. By this point the response is delivered, so a
    failure costs a span and nothing else — which is exactly the trade invariant 1
    describes.
    """
    if capture is None or not capture.enabled:
        return
    try:
        observation, inline_cost, latency = capture.finish(now_ms)
        await report_span(
            send_report,
            backend,
            capture.intent,
            observation,
            attempt_id=str(uuid.uuid4()),
            latency_ms=latency,
            status=capture.status,
            **({"inline_cost_usd": inline_cost} if inline_cost is not None else {}),
        )
        # An outcome fires only on a successful call. A failed request is not an
        # outcome, and recording one inflates the denominator with work that did
        # not happen — making every unit look cheaper than it is.
        if capture.intent.outcome and 200 <= capture.status < 300:
            await report_outcome(send_report, backend, capture.intent)
    except Exception:
        return


def _as_text(body: bytes) -> str | None:
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _read_model(body: bytes) -> str:
    """The requested model, read from the request.

    The response does not always carry it — Anthropic's stream does not — so the
    request is the only reliable source.
    """
    text = _as_text(body)
    if not text:
        return ""
    try:
        parsed: object = json.loads(text)
    except (ValueError, TypeError):
        return ""
    if not isinstance(parsed, dict):
        return ""
    model = cast("Mapping[str, object]", parsed).get("model")
    return model if isinstance(model, str) else ""


__all__ = ["ROUTES", "ProviderRoute", "build_gateway"]
