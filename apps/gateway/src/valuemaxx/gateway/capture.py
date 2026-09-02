"""Turning a provider HTTP exchange into an :class:`AttemptObservation`.

The in-process SDK is handed a response object by a client library. A gateway sees
bytes, so it has to parse them — but the *arithmetic* and the accumulator state
machines are the same, and those encode bugs already found and fixed once. The
Anthropic and OpenAI accumulators are therefore imported from
``valuemaxx.capture.terminal`` rather than rewritten; only the two providers that
package does not yet cover are defined here.

**The subset rule.** Every provider except Anthropic reports a TOTAL prompt count
with cached tokens as a SUBSET of it, under three different field names. Adding the
two together double-counts input, inflating cost silently. It appears here three
times and is the single easiest thing in this file to get wrong:

* OpenAI / OpenRouter — ``prompt_tokens`` includes ``prompt_tokens_details.cached_tokens``
* Gemini — ``promptTokenCount`` includes ``cachedContentTokenCount``
* DeepSeek — ``prompt_tokens`` includes ``prompt_cache_hit_tokens``

Anthropic is the exception: its ``input_tokens`` is already the uncached remainder,
so subtracting the cache read would undercount.
"""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING, Literal, Protocol, cast

from valuemaxx.capture.observation import AttemptObservation
from valuemaxx.capture.terminal import AnthropicStreamAccumulator, OpenAIStreamAccumulator
from valuemaxx.core.tokens import TokenVector

if TYPE_CHECKING:
    from collections.abc import Mapping

Provider = Literal["openai", "anthropic", "gemini", "openrouter", "deepseek"]


class StreamAccumulator(Protocol):
    """The one shape the gateway needs from a provider accumulator.

    ``observe`` takes its event positionally on purpose: the accumulators in
    ``valuemaxx.capture.terminal`` name that parameter ``event`` while the ones here
    name it ``chunk``, and a protocol with a named parameter would reject both
    depending on which spelling it picked.
    """

    def observe(self, chunk: Mapping[str, object], /) -> None: ...
    def mark_cancelled(self) -> None: ...
    def finalize_observation(self, *, provider: str, model: str) -> AttemptObservation: ...


def _as_mapping(value: object) -> Mapping[str, object]:
    """Narrow an untyped payload to a string-keyed mapping, or empty.

    The cast matches ``valuemaxx.capture.terminal``: ``isinstance(x, dict)`` narrows
    to ``dict[Unknown, Unknown]`` under strict typing, which is not a
    ``Mapping[str, object]`` as far as the checker is concerned.
    """
    if isinstance(value, dict):
        return cast("Mapping[str, object]", value)
    return {}


def _as_int(value: object) -> int:
    """Coerce a usage field to a non-negative int. Missing, None or junk is 0."""
    if isinstance(value, bool):  # bool is an int subclass we never want counted
        return 0
    if isinstance(value, int):
        return max(value, 0)
    return 0


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else ""


def new_accumulator(provider: Provider, *, include_usage: bool = False) -> StreamAccumulator:
    """The accumulator for ``provider``.

    ``include_usage`` reaches OpenAI only: it streams usage solely when the caller
    set ``stream_options.include_usage``. The gateway can see that in the request
    body, so it tells the accumulator, which then flags the result partial instead
    of reporting a silent zero for a stream that was never going to carry usage.
    """
    if provider == "anthropic":
        return AnthropicStreamAccumulator()
    if provider == "gemini":
        return GeminiStreamAccumulator()
    if provider == "deepseek":
        return DeepSeekStreamAccumulator()
    # OpenRouter speaks the OpenAI wire shape and accumulates identically; its
    # authoritative usage.cost is read separately by read_inline_cost.
    return OpenAIStreamAccumulator(include_usage=include_usage)


def requested_stream_usage(request_body: str | None) -> bool:
    """Did the caller ask OpenAI to include usage in the stream?"""
    if not request_body:
        return False
    try:
        parsed: object = json.loads(request_body)
    except (ValueError, TypeError):
        return False
    return bool(_as_mapping(_as_mapping(parsed).get("stream_options")).get("include_usage"))


def fold_sse_chunk(acc: StreamAccumulator, chunk: str, carry: str) -> str:
    """Fold one SSE chunk into ``acc``, returning the leftover partial line.

    SSE frames are newline-delimited but a chunk may split one mid-line, so the
    caller threads the remainder back in. ``[DONE]`` is OpenAI's terminator and is
    not JSON; a frame that fails to parse is skipped rather than raising — a
    malformed frame must cost us a token count, never the user's response.
    """
    buffer = carry + chunk
    lines = buffer.split("\n")
    # The last element is either "" (the chunk ended on a newline) or a partial line.
    remainder = lines.pop() if lines else ""
    for line in lines:
        trimmed = line.strip()
        if not trimmed.startswith("data:"):
            continue
        payload = trimmed[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            parsed: object = json.loads(payload)
        except (ValueError, TypeError):
            continue
        event = _as_mapping(parsed)
        if event:
            acc.observe(event)
    return remainder


def observe_non_streaming(
    provider: Provider, body: Mapping[str, object], fallback_model: str
) -> AttemptObservation | None:
    """Map a complete JSON response body to an observation, or ``None``.

    ``None`` means the body carried no usage at all — which is what a provider
    error usually looks like. The caller turns that into an attempt with zero
    tokens and ``partial_recovered`` set, so the error still counts toward the
    fast rollback signals without inventing billed usage.
    """
    model = _as_str(body.get("model")) or fallback_model
    usage = _as_mapping(body.get("usage")) or _as_mapping(body.get("usageMetadata"))
    if not usage:
        return None

    return AttemptObservation(
        provider=provider,
        model=model,
        tokens=_tokens_for(provider, usage),
        is_streaming=False,
        partial_recovered=False,
    )


def _tokens_for(provider: Provider, usage: Mapping[str, object]) -> TokenVector:
    if provider == "anthropic":
        creation = _as_mapping(usage.get("cache_creation"))
        return TokenVector(
            # Already the uncached remainder — do NOT subtract the cache read.
            input_uncached=_as_int(usage.get("input_tokens")),
            cache_read=_as_int(usage.get("cache_read_input_tokens")),
            cache_write_5m=_as_int(creation.get("ephemeral_5m_input_tokens")),
            cache_write_1h=_as_int(creation.get("ephemeral_1h_input_tokens")),
            output=_as_int(usage.get("output_tokens")),
            reasoning=0,
        )

    if provider == "gemini":
        return _gemini_tokens(usage)

    if provider == "deepseek":
        return _deepseek_tokens(usage)

    # OpenAI / OpenRouter.
    prompt = _as_int(usage.get("prompt_tokens"))
    cached = min(
        _as_int(_as_mapping(usage.get("prompt_tokens_details")).get("cached_tokens")), prompt
    )
    completion_details = _as_mapping(usage.get("completion_tokens_details"))
    return TokenVector(
        input_uncached=prompt - cached,
        cache_read=cached,
        cache_write_5m=0,
        cache_write_1h=0,
        output=_as_int(usage.get("completion_tokens")),
        reasoning=_as_int(completion_details.get("reasoning_tokens")),
    )


def _gemini_tokens(usage: Mapping[str, object]) -> TokenVector:
    """Gemini's cached content is a subset of the prompt count, not an addition."""
    prompt = _as_int(usage.get("promptTokenCount"))
    cached = min(_as_int(usage.get("cachedContentTokenCount")), prompt)
    return TokenVector(
        input_uncached=prompt - cached,
        cache_read=cached,
        cache_write_5m=0,
        cache_write_1h=0,
        output=_as_int(usage.get("candidatesTokenCount")),
        reasoning=_as_int(usage.get("thoughtsTokenCount")),
    )


def _deepseek_tokens(usage: Mapping[str, object]) -> TokenVector:
    """DeepSeek reports cache hits as a subset, and can report more than the total.

    The clamp is not defensive dressing: a provider reporting more hits than prompt
    tokens would otherwise produce a negative uncached count, which fails validation
    deep inside pricing with an error that says nothing about where it came from.
    """
    prompt = _as_int(usage.get("prompt_tokens"))
    cache_read = min(_as_int(usage.get("prompt_cache_hit_tokens")), prompt)
    details = _as_mapping(usage.get("completion_tokens_details"))
    return TokenVector(
        input_uncached=prompt - cache_read,
        cache_read=cache_read,
        cache_write_5m=0,
        cache_write_1h=0,
        output=_as_int(usage.get("completion_tokens")),
        reasoning=_as_int(details.get("reasoning_tokens")),
    )


class DeepSeekStreamAccumulator:
    """DeepSeek reports terminal usage on its final chunk, OpenAI-style."""

    def __init__(self) -> None:
        self._usage: Mapping[str, object] = {}
        self._saw_usage = False
        self._cancelled = False

    def observe(self, chunk: Mapping[str, object]) -> None:
        """Each usage block OVERWRITES: these are cumulative terminals, not deltas."""
        usage = _as_mapping(chunk.get("usage"))
        if not usage:
            return
        self._saw_usage = True
        self._usage = usage

    def mark_cancelled(self) -> None:
        self._cancelled = True

    def finalize_observation(self, *, provider: str, model: str) -> AttemptObservation:
        return AttemptObservation(
            provider=provider,
            model=model,
            tokens=_deepseek_tokens(self._usage),
            is_streaming=True,
            partial_recovered=self._cancelled or not self._saw_usage,
        )


class GeminiStreamAccumulator:
    """Gemini repeats ``usageMetadata`` per chunk; the last one is the terminal value."""

    def __init__(self) -> None:
        self._usage: Mapping[str, object] = {}
        self._saw_usage = False
        self._cancelled = False

    def observe(self, chunk: Mapping[str, object]) -> None:
        usage = _as_mapping(chunk.get("usageMetadata"))
        if not usage:
            return
        self._saw_usage = True
        self._usage = usage

    def mark_cancelled(self) -> None:
        self._cancelled = True

    def finalize_observation(self, *, provider: str, model: str) -> AttemptObservation:
        return AttemptObservation(
            provider=provider,
            model=model,
            tokens=_gemini_tokens(self._usage),
            is_streaming=True,
            partial_recovered=self._cancelled or not self._saw_usage,
        )


def read_inline_cost(body: Mapping[str, object]) -> float | None:
    """OpenRouter's authoritative billed cost, when it is actually authoritative.

    This is the one provider that reports what it charged, so the resulting event is
    ``provider_reconciled`` rather than an estimate off a price card. A response that
    flags its own cost as an estimate is refused: a labelled guess must never be
    laundered into the reconciled tier.
    """
    usage = _as_mapping(body.get("usage"))
    if not usage or usage.get("is_estimate") is True:
        return None
    cost = usage.get("cost")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return None
    # NaN and infinity are not costs. Passing either downstream turns into a
    # Decimal conversion error a long way from here.
    return float(cost) if math.isfinite(cost) else None


__all__ = [
    "DeepSeekStreamAccumulator",
    "GeminiStreamAccumulator",
    "Provider",
    "StreamAccumulator",
    "fold_sse_chunk",
    "new_accumulator",
    "observe_non_streaming",
    "read_inline_cost",
    "requested_stream_usage",
]
