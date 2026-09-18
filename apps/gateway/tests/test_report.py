"""Reporting spans and outcomes to the backend.

Both calls happen after the client already holds its response, so neither can add
latency to the proxied request. The wire format is the one the backend already
speaks, so the gateway is just another producer — nothing server-side had to learn
about proxies.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from valuemaxx.capture.observation import AttemptObservation
from valuemaxx.capture.otlp import semconv
from valuemaxx.core.tokens import TokenVector
from valuemaxx.gateway.headers import CaptureIntent, read_intent
from valuemaxx.gateway.report import (
    AI_MARGIN_AGENT_NAME,
    AI_MARGIN_ENTITY_PREFIX,
    Posted,
    TelemetryUnavailableError,
    build_span_attributes,
    outcome_body,
    post,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

TOKENS = TokenVector(
    input_uncached=800,
    cache_read=200,
    cache_write_5m=10,
    cache_write_1h=5,
    output=120,
    reasoning=30,
)


def _obs(**kw: object) -> AttemptObservation:
    return AttemptObservation(
        provider=str(kw.get("provider", "openai")),
        model=str(kw.get("model", "gpt-5.5")),
        tokens=TOKENS,
        is_streaming=bool(kw.get("is_streaming", True)),
        partial_recovered=bool(kw.get("partial_recovered", False)),
    )


def _intent(headers: dict[str, str]) -> CaptureIntent:
    return read_intent(headers, mint_id=lambda: "run_minted")


def test_input_tokens_are_the_total_not_just_the_uncached_part() -> None:
    """gen_ai.usage.input_tokens is the whole prompt; cache classes ride alongside."""
    attrs = build_span_attributes(_intent({"x-vmx-key": "vmx_a"}), _obs(), attempt_id="att_1")

    assert attrs[semconv.GEN_AI_USAGE_INPUT_TOKENS] == TOKENS.total_input
    assert attrs[semconv.AI_MARGIN_CACHE_READ] == 200
    assert attrs[semconv.AI_MARGIN_CACHE_WRITE_5M] == 10
    assert attrs[semconv.AI_MARGIN_CACHE_WRITE_1H] == 5
    assert attrs[semconv.AI_MARGIN_REASONING] == 30


def test_streaming_and_partial_flags_ride_every_span() -> None:
    attrs = build_span_attributes(_intent({}), _obs(partial_recovered=True), attempt_id="att_1")

    assert attrs[semconv.AI_MARGIN_IS_STREAMING] is True
    assert attrs[semconv.AI_MARGIN_PARTIAL_RECOVERED] is True


def test_an_inline_cost_is_labelled_measured() -> None:
    """The provider reported it alongside the tokens, so it is measured.

    This asserted ``provider_reconciled`` for months and passed, because it only ever
    checked the string. ``ProvenanceLabel`` requires a reconciliation_record_id with
    that value, so every such span was rejected 422 at ingest the moment the path
    actually fired. Asserting a label without asserting the backend accepts it is not
    a test of anything; see test_inline_cost_provenance.py for the one that is.
    """
    attrs = build_span_attributes(_intent({}), _obs(), attempt_id="att_1", inline_cost_usd=0.0123)

    assert attrs[semconv.AI_MARGIN_COST_USD] == 0.0123
    assert attrs[semconv.AI_MARGIN_PROVENANCE] == "measured"


def test_no_inline_cost_means_no_provenance_claim() -> None:
    """Silence is correct: the backend prices it and labels it estimated."""
    attrs = build_span_attributes(_intent({}), _obs(), attempt_id="att_1")

    assert semconv.AI_MARGIN_COST_USD not in attrs
    assert semconv.AI_MARGIN_PROVENANCE not in attrs


def test_entity_keys_are_prefixed_one_attribute_each() -> None:
    attrs = build_span_attributes(
        _intent({"x-vmx-entity-customer-id": "cus_9F2a"}), _obs(), attempt_id="att_1"
    )

    assert attrs[f"{AI_MARGIN_ENTITY_PREFIX}customer_id"] == "cus_9F2a"


def test_optional_fields_are_absent_rather_than_empty() -> None:
    """An empty agent name is not an agent named empty string."""
    attrs = build_span_attributes(_intent({}), _obs(), attempt_id="att_1")

    assert AI_MARGIN_AGENT_NAME not in attrs
    assert semconv.AI_MARGIN_CALL_SITE_ID not in attrs
    assert semconv.AI_MARGIN_EXPERIMENT not in attrs


def test_experiment_and_variant_are_recorded_even_though_nothing_reads_them_yet() -> None:
    """A variant stamp cannot be added to traffic after it has already run."""
    attrs = build_span_attributes(
        _intent(
            {
                "x-vmx-experiment": "haiku-vs-opus",
                "x-vmx-variant": "haiku",
                "x-vmx-app": "support",
            }
        ),
        _obs(),
        attempt_id="att_1",
    )

    assert attrs[semconv.AI_MARGIN_EXPERIMENT] == "haiku-vs-opus"
    assert attrs[semconv.AI_MARGIN_VARIANT] == "haiku"
    assert attrs[semconv.AI_MARGIN_APP] == "support"


def test_config_identity_is_always_flagged_weak() -> None:
    """This is a request-local identity; a template learner may strengthen it later."""
    attrs = build_span_attributes(
        _intent({}),
        _obs(),
        attempt_id="att_1",
        config_identity={
            "system_hash": "a" * 64,
            "tools_hash": "b" * 64,
            "params_hash": "c" * 64,
            "config_id": "d" * 64,
        },
    )

    assert attrs[semconv.AI_MARGIN_CONFIG_IDENTITY_WEAK] is True
    assert attrs[semconv.AI_MARGIN_SYSTEM_HASH] == "a" * 64


def test_content_is_only_attached_when_both_halves_are_present() -> None:
    attrs = build_span_attributes(
        _intent({}), _obs(), attempt_id="att_1", prompt_text="p", response_text="r"
    )
    assert attrs["ai.prompt"] == "p"

    only_one = build_span_attributes(_intent({}), _obs(), attempt_id="att_1", prompt_text="p")
    assert "ai.prompt" not in only_one


def test_the_outcome_body_carries_the_run_id_and_names_the_gateway() -> None:
    body = outcome_body(_intent({"x-vmx-outcome": "order_paid", "x-vmx-run-id": "order_1"}))

    assert body == {"name": "order_paid", "run_id": "order_1", "source": "gateway"}


def test_the_outcome_body_includes_entity_keys_when_present() -> None:
    body = outcome_body(
        _intent(
            {
                "x-vmx-outcome": "order_paid",
                "x-vmx-run-id": "order_1",
                "x-vmx-entity-customer-id": "cus_1",
            }
        )
    )

    assert body["entity"] == {"customer_id": "cus_1"}


def test_posted_is_retryable_only_for_transient_statuses() -> None:
    for status in (408, 425, 429, 500, 503):
        assert Posted(status=status).retryable is True
    for status in (200, 400, 401, 404, 422):
        assert Posted(status=status).retryable is False


# ---- delivery ---------------------------------------------------------------------


class _Recorder:
    """Replies with a scripted sequence of statuses and records every call."""

    def __init__(self, *statuses: int) -> None:
        self._statuses = list(statuses)
        self.calls: list[tuple[str, dict[str, str], bytes]] = []

    async def __call__(self, url: str, headers: Mapping[str, str], body: bytes) -> Posted:
        self.calls.append((url, dict(headers), body))
        return Posted(status=self._statuses.pop(0) if self._statuses else 500)


async def _noop_sleep(_seconds: float) -> None:
    return None


async def test_a_successful_post_does_not_retry() -> None:
    send = _Recorder(200)
    await post(send, "https://api.test", "/ingest_otlp_span", "vmx_a", {"a": 1}, sleep=_noop_sleep)

    assert len(send.calls) == 1
    assert send.calls[0][1]["x-api-key"] == "vmx_a"


async def test_a_transient_failure_is_retried_then_succeeds() -> None:
    send = _Recorder(503, 200)
    await post(send, "https://api.test", "/x", "vmx_a", {}, sleep=_noop_sleep)

    assert len(send.calls) == 2


async def test_a_rejection_is_not_retried() -> None:
    """Retrying a wrong payload three times just delays the same rejection."""
    send = _Recorder(422)
    with pytest.raises(TelemetryUnavailableError):
        await post(send, "https://api.test", "/x", "vmx_a", {}, sleep=_noop_sleep)

    assert len(send.calls) == 1


async def test_exhausting_retries_raises_for_the_caller_to_swallow() -> None:
    send = _Recorder(500, 500, 500)
    with pytest.raises(TelemetryUnavailableError):
        await post(send, "https://api.test", "/x", "vmx_a", {}, sleep=_noop_sleep)

    assert len(send.calls) == 3


async def test_no_key_means_nothing_is_sent_at_all() -> None:
    """No key is not an error: the request still flowed, we just cannot attribute it."""
    send = _Recorder(200)
    await post(send, "https://api.test", "/x", None, {}, sleep=_noop_sleep)

    assert send.calls == []


async def test_the_run_id_rides_baggage_url_encoded() -> None:
    send = _Recorder(200)
    await post(
        send,
        "https://api.test",
        "/outcome",
        "vmx_a",
        {},
        baggage={"valuemaxx.run_id": "order/42"},
        sleep=_noop_sleep,
    )

    assert send.calls[0][1]["baggage"] == "valuemaxx.run_id=order%2F42"


async def test_a_trailing_slash_on_the_backend_does_not_double_up() -> None:
    send = _Recorder(200)
    await post(send, "https://api.test/", "/outcome", "vmx_a", {}, sleep=_noop_sleep)

    assert send.calls[0][0] == "https://api.test/outcome"
