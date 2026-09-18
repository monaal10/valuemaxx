"""Reporting to the backend — cost spans and outcomes, out of band.

Both calls happen after the client already holds its response, so neither can add
latency to the proxied request. Both are allowed to fail: the backend being down
must degrade telemetry, never the user's LLM call.

The wire format is the one the backend already speaks (``/ingest_otlp_span`` with
``gen_ai.*`` / ``ai_margin.*`` attributes), so the gateway is just another producer.
Nothing server-side had to learn about proxies.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import quote

from valuemaxx.capture.otlp import semconv
from valuemaxx.gateway.headers import BAGGAGE_RUN_ID_KEY

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping

    from valuemaxx.capture.observation import AttemptObservation
    from valuemaxx.gateway.headers import CaptureIntent

    Send = Callable[[str, Mapping[str, str], bytes], Awaitable["Posted"]]

# These two mirror the TypeScript SDK's semconv exactly but are declared here rather
# than added to `valuemaxx.capture.otlp.semconv`. That module's key set is pinned by
# a generated wire-contract fixture, and widening a shared contract as a side effect
# of a port is how contracts drift. They move there when the OTLP ingest learns to
# read them.
AI_MARGIN_AGENT_NAME = "ai_margin.agent_name"
AI_MARGIN_ENTITY_PREFIX = "ai_margin.entity."

_RETRY_DELAYS_S = (0.0, 0.05, 0.2)
_RETRYABLE_STATUSES = frozenset({408, 425, 429})

AttributeValue = str | int | float | bool


@dataclass(frozen=True, slots=True)
class Posted:
    """The outcome of one delivery attempt."""

    status: int
    body: bytes = b""
    """The response body. Empty for fire-and-forget span reporting, which never
    reads it; the outcome forward hands it back to the caller verbatim."""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def retryable(self) -> bool:
        """Transient statuses only.

        A 400 or a 422 means the payload is wrong, and retrying a wrong payload
        three times just delays the same rejection while holding a connection.
        """
        return self.status in _RETRYABLE_STATUSES or self.status >= 500


class TelemetryUnavailableError(RuntimeError):
    """Delivery failed after every retry. The caller swallows this."""


def build_span_attributes(
    intent: CaptureIntent,
    observation: AttemptObservation,
    *,
    attempt_id: str,
    inline_cost_usd: float | None = None,
    latency_ms: int | None = None,
    status: int | None = None,
    config_identity: Mapping[str, str] | None = None,
    prompt_text: str | None = None,
    response_text: str | None = None,
) -> dict[str, AttributeValue]:
    """Build the span attributes for one captured attempt.

    Optional fields are ABSENT rather than empty. An agent name of "" is not an
    agent, and a zero cost is not a free call — a missing attribute lets the
    backend say "unknown", which a defaulted one cannot.
    """
    tokens = observation.tokens
    attributes: dict[str, AttributeValue] = {
        semconv.GEN_AI_SYSTEM: observation.provider,
        semconv.GEN_AI_REQUEST_MODEL: observation.model,
        # The TOTAL prompt, not just the uncached part; the cache classes ride
        # alongside as their own attributes rather than being netted off here.
        semconv.GEN_AI_USAGE_INPUT_TOKENS: tokens.total_input,
        semconv.GEN_AI_USAGE_OUTPUT_TOKENS: tokens.output,
        semconv.AI_MARGIN_CACHE_READ: tokens.cache_read,
        semconv.AI_MARGIN_CACHE_WRITE_5M: tokens.cache_write_5m,
        semconv.AI_MARGIN_CACHE_WRITE_1H: tokens.cache_write_1h,
        semconv.AI_MARGIN_REASONING: tokens.reasoning,
        semconv.AI_MARGIN_RUN_ID: intent.run_id,
        # One attempt per proxied request. A retry the host makes is a new request
        # and therefore a new attempt, which is what dedup on (run, attempt) expects.
        semconv.AI_MARGIN_ATTEMPT_ID: attempt_id,
        semconv.AI_MARGIN_IS_STREAMING: observation.is_streaming,
        semconv.AI_MARGIN_PARTIAL_RECOVERED: observation.partial_recovered,
    }

    if intent.agent_name:
        attributes[AI_MARGIN_AGENT_NAME] = intent.agent_name
    if latency_ms is not None:
        attributes[semconv.AI_MARGIN_LATENCY_MS] = latency_ms
    if status is not None:
        attributes[semconv.AI_MARGIN_HTTP_STATUS] = status
    if intent.call_site_id:
        attributes[semconv.AI_MARGIN_CALL_SITE_ID] = intent.call_site_id

    if config_identity:
        attributes[semconv.AI_MARGIN_SYSTEM_HASH] = config_identity["system_hash"]
        attributes[semconv.AI_MARGIN_TOOLS_HASH] = config_identity["tools_hash"]
        attributes[semconv.AI_MARGIN_PARAMS_HASH] = config_identity["params_hash"]
        attributes[semconv.AI_MARGIN_CONFIG_IDENTITY] = config_identity["config_id"]
        # A request-local raw identity. A stateful template learner can strengthen
        # it later; never overclaim that work here.
        attributes[semconv.AI_MARGIN_CONFIG_IDENTITY_WEAK] = True

    if prompt_text is not None and response_text is not None:
        attributes["ai.prompt"] = prompt_text
        attributes["ai.response.text"] = response_text

    # Recorded with no engine reading them yet: a variant stamp cannot be added to
    # traffic after it has already run, so history has to carry it from the start.
    if intent.experiment:
        attributes[semconv.AI_MARGIN_EXPERIMENT] = intent.experiment
    if intent.variant:
        attributes[semconv.AI_MARGIN_VARIANT] = intent.variant
    if intent.app:
        attributes[semconv.AI_MARGIN_APP] = intent.app

    for name, value in intent.entity_keys.items():
        attributes[f"{AI_MARGIN_ENTITY_PREFIX}{name}"] = value

    if inline_cost_usd is not None:
        # MEASURED, not provider_reconciled. The provider reported this cost in the same
        # response as the tokens, so it is measured from an authoritative source -- not
        # computed off a price card (estimated), and not matched against a separate
        # billing record (reconciled). ProvenanceLabel enforces that distinction: a
        # *_reconciled label without a reconciliation_record_id is rejected, which made
        # the backend 422 every span this path touched and lose the whole attempt.
        attributes[semconv.AI_MARGIN_COST_USD] = inline_cost_usd
        attributes[semconv.AI_MARGIN_PROVENANCE] = "measured"

    return attributes


def outcome_body(intent: CaptureIntent) -> dict[str, object]:
    """The body for an outcome the caller declared with ``x-vmx-outcome``."""
    body: dict[str, object] = {
        "name": intent.outcome,
        "run_id": intent.run_id,
        "source": "gateway",
    }
    if intent.entity_keys:
        body["entity"] = dict(intent.entity_keys)
    return body


async def post(
    send: Send,
    backend: str,
    path: str,
    key: str | None,
    body: object,
    *,
    baggage: Mapping[str, str] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Deliver one payload, retrying transient failures.

    No key means no capture — the request still flowed, we simply have nowhere to
    attribute it.

    Raises:
        TelemetryUnavailableError: every attempt failed. The caller swallows it.
    """
    if not key:
        return

    headers = {"content-type": "application/json", "x-api-key": key}
    if baggage:
        headers["baggage"] = ",".join(f"{k}={quote(v, safe='')}" for k, v in baggage.items())

    url = f"{backend.rstrip('/')}{path}"
    payload = json.dumps(body).encode("utf-8")
    last: Posted | None = None

    for delay in _RETRY_DELAYS_S:
        if delay:
            await sleep(delay)
        try:
            result = await send(url, headers, payload)
        except Exception:
            continue
        if result.ok:
            return
        last = result
        if not result.retryable:
            raise TelemetryUnavailableError(
                f"valuemaxx telemetry rejected with HTTP {result.status}"
            )

    detail = f"HTTP {last.status}" if last else "transport error"
    raise TelemetryUnavailableError(f"valuemaxx telemetry unavailable after retries ({detail})")


async def report_span(
    send: Send,
    backend: str,
    intent: CaptureIntent,
    observation: AttemptObservation,
    **kwargs: object,
) -> None:
    """Ship one captured attempt to the backend's span ingest."""
    attributes = build_span_attributes(intent, observation, **kwargs)  # type: ignore[arg-type]
    await post(send, backend, "/ingest_otlp_span", intent.key, {"attributes": attributes})


async def report_outcome(send: Send, backend: str, intent: CaptureIntent) -> None:
    """Record the outcome the caller declared with ``x-vmx-outcome``.

    The run id rides the W3C ``baggage`` header rather than the body: that is the
    backend's resolver channel, and it means the binding tier is decided
    server-side by the cascade. A caller states what happened; it never states how
    much to trust the link.
    """
    await post(
        send,
        backend,
        "/outcome",
        intent.key,
        outcome_body(intent),
        baggage={BAGGAGE_RUN_ID_KEY: intent.run_id},
    )


async def forward_outcome(
    send: Send,
    backend: str,
    path_with_query: str,
    key: str,
    body: bytes,
    *,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Posted:
    """Forward a directly-posted outcome and hand the backend's answer back.

    Unlike span reporting this is SYNCHRONOUS from the caller's point of view: they
    are waiting on the result, so a rejected outcome has to say so rather than
    disappearing into a background task and reporting a cheerful 200.

    Never raises. A backend that never answers becomes an explicit 503, which a
    host can see and retry, rather than a stack trace and an unstable response.
    """
    url = f"{backend.rstrip('/')}{path_with_query}"
    headers = {"content-type": "application/json", "x-api-key": key}
    last: Posted | None = None

    for delay in _RETRY_DELAYS_S:
        if delay:
            await sleep(delay)
        try:
            result = await send(url, headers, body)
        except Exception:
            continue
        last = result
        if result.ok or not result.retryable:
            return result

    return last or Posted(
        status=503,
        body=b'{"error":"telemetry_unavailable","message":"outcome backend unavailable"}',
    )


__all__ = [
    "AI_MARGIN_AGENT_NAME",
    "AI_MARGIN_ENTITY_PREFIX",
    "Posted",
    "TelemetryUnavailableError",
    "build_span_attributes",
    "forward_outcome",
    "outcome_body",
    "post",
    "report_outcome",
    "report_span",
]
