"""Turning a provider HTTP exchange into an observation — the Python port.

These mirror the TypeScript gateway's tests case for case. That is deliberate: the
arithmetic here encodes bugs already found and fixed once (Anthropic's cumulative
output overwrite, Gemini's cached-content subset rule, DeepSeek's cache-hit clamp),
and a port that re-derives them from scratch re-earns them.

The subset rule appears three times under three different field names and is the
single easiest thing to get wrong: every provider reports a TOTAL prompt count with
cached tokens as a SUBSET of it. Adding cached to prompt double-counts input, which
inflates cost silently and in the direction that flatters nobody.
"""

from __future__ import annotations

from valuemaxx.gateway.capture import (
    DeepSeekStreamAccumulator,
    GeminiStreamAccumulator,
    fold_sse_chunk,
    new_accumulator,
    observe_non_streaming,
    read_inline_cost,
    requested_stream_usage,
)

# ---- non-streaming ---------------------------------------------------------------


def test_openai_prompt_tokens_include_cached_so_uncached_is_the_remainder() -> None:
    obs = observe_non_streaming(
        "openai",
        {
            "model": "gpt-5.5",
            "usage": {
                "prompt_tokens": 1842,
                "completion_tokens": 200,
                "prompt_tokens_details": {"cached_tokens": 1024},
                "completion_tokens_details": {"reasoning_tokens": 64},
            },
        },
        "fallback",
    )

    assert obs is not None
    assert obs.tokens.input_uncached == 818
    assert obs.tokens.cache_read == 1024
    assert obs.tokens.output == 200
    assert obs.tokens.reasoning == 64
    assert obs.is_streaming is False


def test_gemini_cached_content_is_a_subset_of_the_prompt_count() -> None:
    obs = observe_non_streaming(
        "gemini",
        {
            "model": "gemini-3-flash",
            "usageMetadata": {
                "promptTokenCount": 1000,
                "cachedContentTokenCount": 400,
                "candidatesTokenCount": 120,
                "thoughtsTokenCount": 30,
            },
        },
        "fallback",
    )

    assert obs is not None
    # 1000 total, 400 of it cached -> 600 uncached. NOT 1400.
    assert obs.tokens.input_uncached == 600
    assert obs.tokens.cache_read == 400
    assert obs.tokens.reasoning == 30


def test_anthropic_input_tokens_exclude_cache_so_they_are_not_subtracted() -> None:
    """Anthropic differs: input_tokens is ALREADY the uncached count."""
    obs = observe_non_streaming(
        "anthropic",
        {
            "model": "claude-haiku-4-5",
            "usage": {
                "input_tokens": 600,
                "cache_read_input_tokens": 400,
                "cache_creation": {
                    "ephemeral_5m_input_tokens": 50,
                    "ephemeral_1h_input_tokens": 10,
                },
                "output_tokens": 120,
            },
        },
        "fallback",
    )

    assert obs is not None
    assert obs.tokens.input_uncached == 600
    assert obs.tokens.cache_read == 400
    assert obs.tokens.cache_write_5m == 50
    assert obs.tokens.cache_write_1h == 10


def test_deepseek_cache_hits_are_clamped_to_the_prompt_count() -> None:
    """A provider reporting more cache hits than prompt tokens must not go negative."""
    obs = observe_non_streaming(
        "deepseek",
        {
            "model": "deepseek-v4",
            "usage": {
                "prompt_tokens": 100,
                "prompt_cache_hit_tokens": 250,
                "completion_tokens": 40,
            },
        },
        "fallback",
    )

    assert obs is not None
    assert obs.tokens.cache_read == 100
    assert obs.tokens.input_uncached == 0


def test_openrouter_uses_the_openai_shape() -> None:
    obs = observe_non_streaming(
        "openrouter",
        {"model": "x", "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
        "fallback",
    )

    assert obs is not None
    assert obs.tokens.input_uncached == 10


def test_a_body_without_usage_yields_no_observation() -> None:
    """A provider error commonly omits usage; that is not an observation."""
    assert observe_non_streaming("openai", {"model": "gpt-5.5"}, "fallback") is None


def test_the_model_falls_back_when_the_body_omits_it() -> None:
    obs = observe_non_streaming("openai", {"usage": {"prompt_tokens": 1}}, "from-request")

    assert obs is not None
    assert obs.model == "from-request"


# ---- inline cost ------------------------------------------------------------------


def test_openrouter_inline_cost_is_read() -> None:
    assert read_inline_cost({"usage": {"cost": 0.0123}}) == 0.0123


def test_a_self_declared_estimate_is_refused() -> None:
    """A labelled guess must never be laundered into the reconciled tier."""
    assert read_inline_cost({"usage": {"cost": 0.0123, "is_estimate": True}}) is None


def test_a_missing_or_non_numeric_cost_is_none() -> None:
    assert read_inline_cost({"usage": {}}) is None
    assert read_inline_cost({"usage": {"cost": "0.01"}}) is None
    assert read_inline_cost({}) is None


# ---- request inspection -----------------------------------------------------------


def test_include_usage_is_detected_in_the_request_body() -> None:
    assert requested_stream_usage('{"stream_options":{"include_usage":true}}') is True
    assert requested_stream_usage('{"stream_options":{"include_usage":false}}') is False
    assert requested_stream_usage('{"stream":true}') is False
    assert requested_stream_usage(None) is False
    assert requested_stream_usage("not json at all") is False


# ---- SSE folding ------------------------------------------------------------------


def _openai_events(output: int) -> list[str]:
    return [
        'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n',
        f'data: {{"usage":{{"prompt_tokens":100,"completion_tokens":{output},'
        f'"prompt_tokens_details":{{"cached_tokens":40}}}}}}\n\n',
        "data: [DONE]\n\n",
    ]


def test_folding_a_stream_recovers_terminal_usage() -> None:
    acc = new_accumulator("openai", include_usage=True)
    carry = ""
    for event in _openai_events(25):
        carry = fold_sse_chunk(acc, event, carry)

    obs = acc.finalize_observation(provider="openai", model="gpt-5.5")
    assert obs.tokens.output == 25
    assert obs.tokens.cache_read == 40
    assert obs.tokens.input_uncached == 60
    assert obs.partial_recovered is False


def test_a_frame_split_across_chunks_is_reassembled() -> None:
    """SSE frames are newline-delimited; a chunk can land mid-line."""
    whole = "".join(_openai_events(25))
    acc = new_accumulator("openai", include_usage=True)
    carry = ""
    for i in range(0, len(whole), 7):
        carry = fold_sse_chunk(acc, whole[i : i + 7], carry)

    obs = acc.finalize_observation(provider="openai", model="gpt-5.5")
    assert obs.tokens.output == 25


def test_a_malformed_frame_is_skipped_not_fatal() -> None:
    """A frame we cannot parse costs a token count, never the user's response."""
    acc = new_accumulator("openai", include_usage=True)
    carry = fold_sse_chunk(acc, "data: {not json\n\n", "")
    for event in _openai_events(9):
        carry = fold_sse_chunk(acc, event, carry)

    assert acc.finalize_observation(provider="openai", model="m").tokens.output == 9


def test_a_stream_without_include_usage_is_flagged_partial_not_zero() -> None:
    """Reporting a confident zero for a stream that never carries usage is a lie."""
    acc = new_accumulator("openai", include_usage=False)
    fold_sse_chunk(acc, 'data: {"choices":[{"delta":{"content":"x"}}]}\n\n', "")

    obs = acc.finalize_observation(provider="openai", model="m")
    assert obs.partial_recovered is True
    assert obs.tokens.output == 0


def test_a_cancelled_stream_recovers_what_it_has_and_flags_partial() -> None:
    acc = new_accumulator("deepseek")
    fold_sse_chunk(acc, 'data: {"usage":{"prompt_tokens":10,"completion_tokens":3}}\n\n', "")
    acc.mark_cancelled()

    obs = acc.finalize_observation(provider="deepseek", model="deepseek-v4")
    assert obs.tokens.output == 3
    assert obs.partial_recovered is True


# ---- provider accumulators --------------------------------------------------------


def test_deepseek_stream_accumulator_uses_terminal_usage() -> None:
    acc = DeepSeekStreamAccumulator()
    acc.observe({"usage": {"prompt_tokens": 100, "completion_tokens": 5}})
    acc.observe(
        {"usage": {"prompt_tokens": 100, "prompt_cache_hit_tokens": 30, "completion_tokens": 12}}
    )

    obs = acc.finalize_observation(provider="deepseek", model="deepseek-v4")
    # The LAST usage block wins — these are cumulative terminal values, not deltas.
    assert obs.tokens.output == 12
    assert obs.tokens.cache_read == 30
    assert obs.tokens.input_uncached == 70


def test_gemini_stream_accumulator_applies_the_subset_rule() -> None:
    acc = GeminiStreamAccumulator()
    acc.observe(
        {
            "usageMetadata": {
                "promptTokenCount": 900,
                "cachedContentTokenCount": 300,
                "candidatesTokenCount": 50,
                "thoughtsTokenCount": 20,
            }
        }
    )

    obs = acc.finalize_observation(provider="gemini", model="gemini-3-flash")
    assert obs.tokens.input_uncached == 600
    assert obs.tokens.cache_read == 300
    assert obs.tokens.reasoning == 20
    assert obs.partial_recovered is False


def test_new_accumulator_returns_the_right_type_per_provider() -> None:
    assert isinstance(new_accumulator("deepseek"), DeepSeekStreamAccumulator)
    assert isinstance(new_accumulator("gemini"), GeminiStreamAccumulator)
    # openrouter speaks the OpenAI wire shape and accumulates identically
    assert type(new_accumulator("openrouter")) is type(new_accumulator("openai"))
