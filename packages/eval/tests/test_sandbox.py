"""The sandbox egress policy, and the executor that runs one arm inside it."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalArtifact,
    EvalBaseUrlEnv,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
)
from valuemaxx.eval.runner import LaunchResult
from valuemaxx.eval.sandbox import (
    SandboxLauncher,
    SandboxLaunchRequest,
    network_policy_for,
)

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 9, 1, tzinfo=UTC)
_GATEWAY = "https://gw.valuemaxx.dev"


def _artifact(**over: object) -> EvalArtifact:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "call_site_id": "cs_1",
        "sprite": "acme-filter-content",
        "checkpoint": "v7",
        "egress": EvalEgressTier.GATEWAY_ONLY,
        "allowed_hosts": (),
        "spec": EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=600,
        ),
        "built_at": _NOW,
    }
    kwargs.update(over)
    return EvalArtifact(**kwargs)  # type: ignore[arg-type]


def _rules(**over: object) -> list[dict[str, str]]:
    return network_policy_for(_artifact(**over), gateway_url=_GATEWAY)["rules"]  # type: ignore[index,return-value]


def test_the_policy_always_ends_in_deny_everything() -> None:
    """Sprites has NO default-deny: an empty rules array means no enforcement at all.

    So `gateway_only` is not the absence of rules, it is an explicit terminal deny.
    Forgetting it produces a silently unrestricted sandbox, which is exactly what the
    tier exists to prevent.
    """
    for rules in (
        _rules(),
        _rules(egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=("api.acme.com",)),
    ):
        assert rules[-1] == {"domain": "*", "action": "deny"}


def test_gateway_only_reaches_the_gateway_and_nothing_else() -> None:
    rules = _rules()
    assert rules == [
        {"domain": "gw.valuemaxx.dev", "action": "allow"},
        {"domain": "*", "action": "deny"},
    ]


def test_declared_hosts_are_added_to_the_gateway_never_instead_of_it() -> None:
    """A policy that blocked our own gateway would serve no arm at all."""
    rules = _rules(
        egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=("api.acme.com", "vec.acme.com")
    )
    allowed = [r["domain"] for r in rules if r["action"] == "allow"]
    assert allowed == ["gw.valuemaxx.dev", "api.acme.com", "vec.acme.com"]


def test_no_wildcard_is_ever_allowed_even_though_sprites_accepts_them() -> None:
    """`*.acme.com` grants far more than a customer picturing one host expects."""
    rules = _rules(egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=("api.acme.com",))
    assert not [r for r in rules if r["action"] == "allow" and "*" in r["domain"]]


def test_a_gateway_url_with_a_port_or_path_still_yields_a_bare_host() -> None:
    """The policy matches domains; a URL or host:port would match nothing."""
    policy = network_policy_for(
        _artifact(), gateway_url="https://gw.valuemaxx.dev:443/x/tok/candidate"
    )
    assert policy["rules"][0] == {"domain": "gw.valuemaxx.dev", "action": "allow"}  # type: ignore[index]


def test_a_gateway_url_we_cannot_read_is_refused_rather_than_left_open() -> None:
    """An unparseable gateway must not degrade into a policy that allows everything."""
    for bad in ("", "not a url", "https://"):
        with pytest.raises(ValueError, match="gateway"):
            network_policy_for(_artifact(), gateway_url=bad)


# ---- the executor -------------------------------------------------------------------


class _Client:
    """Records what the sandbox was asked to do, and replays a canned result."""

    def __init__(self, result: LaunchResult | None = None) -> None:
        self.result = result or LaunchResult(exit_code=0, output="{}", timed_out=False)
        self.requests: list[SandboxLaunchRequest] = []

    def run(self, request: SandboxLaunchRequest) -> LaunchResult:
        self.requests.append(request)
        return self.result


def _launcher(client: _Client) -> SandboxLauncher:
    return SandboxLauncher(artifact=_artifact(), gateway_url=_GATEWAY, client=client)


def test_the_executor_satisfies_the_same_shape_as_the_ci_runner() -> None:
    """One runner, two executors: run_eval_job does not learn where a job ran."""
    client = _Client()
    result = _launcher(client)(
        command=("bun", "run", "eval"), env={"ANTHROPIC_BASE_URL": "x"}, timeout_seconds=600
    )
    assert result.exit_code == 0
    (request,) = client.requests
    assert request.command == ("bun", "run", "eval")
    assert (request.sprite, request.checkpoint) == ("acme-filter-content", "v7")


def test_every_invocation_carries_its_egress_policy() -> None:
    """Constructed from the artifact per run, never configured once and trusted."""
    client = _Client()
    _launcher(client)(command=("bun",), env={}, timeout_seconds=600)
    (request,) = client.requests
    assert request.network_policy["rules"][-1] == {"domain": "*", "action": "deny"}  # type: ignore[index]


def test_an_invocation_may_not_outlive_the_artifact_cap() -> None:
    """A caller asking for longer than the artifact declared does not get it."""
    client = _Client()
    _launcher(client)(command=("bun",), env={}, timeout_seconds=99_999)
    assert client.requests[0].timeout_seconds == 600


def test_a_whole_job_runs_through_the_sandbox_unchanged() -> None:
    """The seam's whole point: run_eval_job is identical for CI and for a sandbox.

    Same paired result, same grading, same rungs — only the executor differs.
    """
    import json

    from valuemaxx.domain.eval import CustomerEvalJob, EvalJobArm
    from valuemaxx.eval.runner import run_eval_job

    def _promptfoo() -> str:
        rows = [
            {
                "testIdx": i,
                "success": True,
                "testCase": {"description": f"c{i}"},
                "gradingResult": {
                    "pass": True,
                    "componentResults": [{"pass": True, "assertion": {"type": "contains"}}],
                },
            }
            for i in range(2)
        ]
        return json.dumps({"results": {"results": rows}})

    client = _Client(LaunchResult(exit_code=0, output=_promptfoo(), timed_out=False))
    job = CustomerEvalJob(
        tenant_id=_TENANT,
        job_id="job_1",
        experiment_id="exp_1",
        call_site_id="cs_1",
        arms=(
            EvalJobArm(variant="incumbent", config_identity="a" * 64),
            EvalJobArm(variant="candidate", config_identity="b" * 64),
        ),
        gateway_url=_GATEWAY,
        result_url="https://api.test/record_eval_run",
        deadline=_NOW,
    )
    result = run_eval_job(job, spec=_artifact().spec, job_token="jt_a1b2", launch=_launcher(client))

    assert result.decided is True
    assert len(result.paired_case_ids) == 2
    # One sandbox per arm, each with its own freshly built policy.
    assert len(client.requests) == 2
    assert all(r.network_policy["rules"][-1]["action"] == "deny" for r in client.requests)  # type: ignore[index]
    # And each arm was addressed at the gateway, exactly as the CI runner does it.
    assert [r.env["ANTHROPIC_BASE_URL"] for r in client.requests] == [
        f"{_GATEWAY}/x/jt_a1b2/incumbent/anthropic",
        f"{_GATEWAY}/x/jt_a1b2/candidate/anthropic",
    ]
