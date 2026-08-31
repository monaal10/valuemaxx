"""Serving an experiment arm from the gateway that is actually on the request path.

This is the gateway customers call, and the only one. Arm handling lives here
because this is where a request can actually be changed on its way to a provider.
"""

from __future__ import annotations

import json

import pytest
from valuemaxx.gateway.arm import read_arm_address
from valuemaxx.gateway.config import (
    apply_bounded_patch,
    parse_experiment_policy,
    prepare_request_body,
)

_POLICY = json.dumps(
    {
        "experimentId": "exp_1",
        "jobToken": "jt_a1b2",
        "provider": "anthropic",
        "callSiteId": "cs_1",
        "sourceModel": "claude-opus-4-6",
        "arms": [
            {"variant": "incumbent", "patch": {}},
            {"variant": "candidate", "patch": {"model": "claude-haiku-4-5-20251001"}},
        ],
    }
)


def _body(model: str = "claude-opus-4-6") -> bytes:
    return json.dumps({"model": model, "max_tokens": 100, "messages": []}).encode()


def _prepare(**over: object) -> tuple[bytes, str | None, bool]:
    kwargs: dict[str, object] = {
        "provider": "anthropic",
        "body": _body(),
        "job_token": "jt_a1b2",
        "variant": "candidate",
        "policy_raw": _POLICY,
        "enforcement_enabled": True,
    }
    kwargs.update(over)
    prepared = prepare_request_body(**kwargs)  # type: ignore[arg-type]
    return prepared.body, prepared.variant, prepared.applied


def test_the_arm_is_read_from_the_path() -> None:
    address = read_arm_address("/x/jt_a1b2/candidate/anthropic/v1/messages")
    assert address is not None
    assert (address.job_token, address.variant, address.rest) == (
        "jt_a1b2",
        "candidate",
        "/anthropic/v1/messages",
    )


def test_ordinary_traffic_is_untouched() -> None:
    assert read_arm_address("/anthropic/v1/messages") is None
    assert read_arm_address("/healthz") is None


def test_a_malformed_arm_address_is_refused_not_proxied_blind() -> None:
    for path in ("/x", "/x/", "/x/jt", "/x/jt/candidate", "/x//candidate/anthropic"):
        assert read_arm_address(path) is None


def test_no_traversal_is_representable_in_an_arm_address() -> None:
    for path in ("/x/../../etc/anthropic/v1", "/x/jt/cand.idate/anthropic/v1"):
        assert read_arm_address(path) is None


def test_the_candidate_arm_is_served_its_model() -> None:
    body, variant, applied = _prepare()
    assert json.loads(body)["model"] == "claude-haiku-4-5-20251001"
    assert (variant, applied) == ("candidate", True)


def test_the_incumbent_arm_is_served_the_hosts_own_body() -> None:
    body, variant, applied = _prepare(variant="incumbent")
    assert body == _body()
    assert (variant, applied) == ("incumbent", True)


def test_the_suites_own_grader_is_left_alone() -> None:
    """vibechk pins a separate model as its rubric grader on the same base URL.

    Patching it would swap the JUDGE rather than the thing being judged, and the run
    would look perfectly healthy while measuring nothing.
    """
    grader = _body("claude-sonnet-4-6")
    body, variant, _ = _prepare(body=grader)
    assert body == grader
    assert variant is None


def test_an_unservable_arm_is_reported_not_silently_downgraded() -> None:
    """Both arms as the incumbent means every candidate looks at parity."""
    _, variant, applied = _prepare(enforcement_enabled=False)
    assert (variant, applied) == ("candidate", False)


def test_a_token_the_policy_does_not_name_serves_nothing() -> None:
    _, variant, _ = _prepare(job_token="jt_wrong")
    assert variant is None


def test_only_the_three_authorized_levers_may_be_patched() -> None:
    assert parse_experiment_policy(_POLICY) is not None
    assert parse_experiment_policy(None) is None
    assert parse_experiment_policy("{") is None
    bad_policies: tuple[dict[str, object], ...] = (
        {"experimentId": "e", "provider": "anthropic", "callSiteId": "c", "arms": []},
        {
            "experimentId": "e",
            "provider": "anthropic",
            "callSiteId": "c",
            "arms": [{"variant": "a", "patch": {"temperature": 0.5}}],
        },
        # a duplicate variant makes the served arm unknowable
        {
            "experimentId": "e",
            "provider": "anthropic",
            "callSiteId": "c",
            "arms": [{"variant": "a", "patch": {}}, {"variant": "a", "patch": {}}],
        },
    )
    for bad in bad_policies:
        assert parse_experiment_policy(json.dumps(bad)) is None


def test_gemini_refuses_a_model_patch_because_it_names_the_model_in_the_url() -> None:
    """A body field the provider never reads would stamp a model that never served."""
    assert apply_bounded_patch("gemini", _body(), {"model": "gemini-3-flash"}) is None


@pytest.mark.parametrize("provider", ["openai", "anthropic", "deepseek"])
def test_a_token_cap_lands_on_the_field_the_body_already_uses(provider: str) -> None:
    patched = apply_bounded_patch(provider, _body(), {"maxTokens": 64})
    assert patched is not None
    assert json.loads(patched)["max_tokens"] == 64


def test_openai_respects_a_body_that_uses_the_newer_token_field() -> None:
    body = json.dumps({"model": "gpt-5", "max_completion_tokens": 500}).encode()
    patched = apply_bounded_patch("openai", body, {"maxTokens": 64})
    assert patched is not None
    assert json.loads(patched)["max_completion_tokens"] == 64
