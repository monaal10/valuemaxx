"""OpenRouter only reports what it charged when the request asks it to.

A customer pointed real traffic at /openrouter, every call succeeded, OpenRouter
billed them, and the console showed no cost at all. OpenRouter returns `usage.cost`
only when the body carries `usage: {include: true}`; without it the response has token
counts and no price, so `read_inline_cost` has nothing to read.

This is the one thing worth changing a request for. It does not touch the model, the
prompt, the tools or the output, so the completion the caller gets back is the one
they asked for. What it changes is whether the provider tells us what it charged.
"""

from __future__ import annotations

import json

from valuemaxx.gateway.config import prepare_request_body

BODY = json.dumps(
    {"model": "anthropic/claude-sonnet-4", "messages": [{"role": "user", "content": "hi"}]}
).encode()


def _usage(raw: bytes) -> object:
    return json.loads(raw).get("usage")


def test_openrouter_requests_ask_for_usage_accounting() -> None:
    prepared = prepare_request_body(provider="openrouter", body=BODY)
    assert _usage(prepared.body) == {"include": True}


def test_the_rest_of_the_body_is_untouched() -> None:
    prepared = prepare_request_body(provider="openrouter", body=BODY)
    sent, original = json.loads(prepared.body), json.loads(BODY)
    assert sent["model"] == original["model"]
    assert sent["messages"] == original["messages"]
    assert set(sent) - set(original) == {"usage"}


def test_a_caller_who_set_usage_themselves_is_not_overridden() -> None:
    """Their body is theirs. We add what is missing, we do not rewrite what is there."""
    own = json.dumps({"model": "m", "usage": {"include": False}}).encode()
    assert _usage(prepare_request_body(provider="openrouter", body=own).body) == {"include": False}


def test_other_providers_are_untouched() -> None:
    """Only OpenRouter prices inline. Adding this elsewhere would be a 400 waiting to happen."""
    for provider in ("openai", "anthropic", "gemini", "deepseek"):
        assert prepare_request_body(provider=provider, body=BODY).body == BODY


def test_a_body_we_cannot_parse_is_forwarded_byte_for_byte() -> None:
    """Invariant 1 beats invariant 2: never break the caller to get a better number."""
    for raw in (b"", b"not json", b"[1,2,3]"):
        assert prepare_request_body(provider="openrouter", body=raw).body == raw


def test_bypass_still_wins() -> None:
    """The host's own escape hatch beats everything, including this."""
    assert prepare_request_body(provider="openrouter", body=BODY, bypass=True).body == BODY
