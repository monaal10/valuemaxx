"""Running a customer's suite against one candidate, and refusing when we cannot."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from typing_extensions import override
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalArtifact,
    EvalBaseUrlEnv,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
    ProviderKeyRef,
)
from valuemaxx.domain.optimization import ApplicationMode, OptimizationControlPolicy
from valuemaxx.eval.runner import LaunchResult
from valuemaxx.server.eval_gate import SandboxEvalGate

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from valuemaxx.eval.sandbox import SandboxLaunchRequest

_TENANT = TenantId(UUID("11111111-1111-1111-1111-111111111111"))
_NOW = datetime(2026, 9, 1, tzinfo=UTC)


def _artifact() -> EvalArtifact:
    return EvalArtifact(
        tenant_id=_TENANT,
        call_site_id="cs_1",
        sprite="vmx-abc",
        checkpoint="v2",
        egress=EvalEgressTier.GATEWAY_ONLY,
        spec=EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=900,
        ),
        built_at=_NOW,
    )


def _policy() -> OptimizationControlPolicy:
    return OptimizationControlPolicy(
        tenant_id=_TENANT,
        id="policy-1",
        call_site_id="cs_1",
        incumbent_model="claude-opus-4-6",
        enabled=True,
        mode=ApplicationMode.APPROVE,
        provider_key_refs=(ProviderKeyRef(provider="anthropic", secret_ref="ANTHROPIC_API_KEY"),),
        minimum_new_calls=10,
        cooldown_hours=1,
        max_latency_factor=Decimal("1.5"),
        max_candidates=3,
        customer_evals_enabled=True,
        updated_at=_NOW,
    )


class _Artifacts:
    def __init__(self, artifact: EvalArtifact | None) -> None:
        self._artifact = artifact

    def get_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> EvalArtifact | None:
        del tenant_id, call_site_id
        return self._artifact


class _Policies:
    def __init__(self, *, fail: bool = False) -> None:
        self.published: list[Mapping[str, object]] = []
        self.withdrawn = 0
        self.fail = fail

    def publish(self, policy: Mapping[str, object]) -> None:
        if self.fail:
            raise RuntimeError("gateway unreachable")
        self.published.append(policy)

    def withdraw(self) -> None:
        self.withdrawn += 1


_PROMPTFOO = """
{"results": {"results": [
 {"testCase": {"description": "c1"}, "success": true,
  "gradingResult": {"componentResults": [{"pass": true, "assertion": {"type": "contains"}}]}}
]}}
"""


class _Sandbox:
    def __init__(self, output: str | None = _PROMPTFOO, exit_code: int = 0) -> None:
        self.output = output
        self.exit_code = exit_code
        self.requests: list[SandboxLaunchRequest] = []

    def run(self, request: SandboxLaunchRequest) -> LaunchResult:
        self.requests.append(request)
        return LaunchResult(exit_code=self.exit_code, output=self.output, timed_out=False)


def _gate(artifacts: _Artifacts, sandbox: _Sandbox, policies: _Policies | None) -> SandboxEvalGate:
    return SandboxEvalGate(
        artifacts=artifacts,  # type: ignore[arg-type]
        sandbox=sandbox,
        policies=policies,
        gateway_url="https://gw.example.com",
        result_url="https://app.example.com/v1/eval_result",
        job_secret="x" * 48,
        margin=Decimal("0.05"),
    )


# --- the refusals that prevent a meaningless measurement ------------------------------


def test_no_uploaded_suite_is_a_stated_non_result() -> None:
    """Evals are ON for this call site but nobody uploaded a suite. Said plainly rather
    than passed: the customer asked for this gate."""
    outcome = _gate(_Artifacts(None), _Sandbox(), _Policies())(_policy(), "haiku", "cyc-1")
    assert outcome.passed is None
    assert outcome.reason == "no_uploaded_suite_for_call_site"


def test_without_a_policy_publisher_the_gate_refuses_to_run() -> None:
    """The important refusal. With no way to tell the gateway about these arms, the
    candidate arm is served the INCUMBENT's model and the suite reports a flawless,
    meaningless parity. Refusing beats measuring nothing."""
    sandbox = _Sandbox()
    outcome = _gate(_Artifacts(_artifact()), sandbox, None)(_policy(), "haiku", "cyc-1")
    assert outcome.passed is None
    assert outcome.reason == "no_policy_publisher_configured"
    assert sandbox.requests == []  # nothing was run, so nothing was spent


# --- the run ---------------------------------------------------------------------------


def test_the_arms_are_published_before_the_suite_runs() -> None:
    policies = _Policies()
    sandbox = _Sandbox()
    _gate(_Artifacts(_artifact()), sandbox, policies)(_policy(), "claude-haiku-4-5", "cyc-1")

    assert len(policies.published) == 1
    published = policies.published[0]
    assert published["callSiteId"] == "cs_1"
    # The incumbent arm patches nothing: it is the config they already run.
    arms = published["arms"]
    assert isinstance(arms, list)
    assert arms[0] == {"variant": "incumbent", "patch": {}}
    assert arms[1] == {"variant": "candidate", "patch": {"model": "claude-haiku-4-5"}}


def test_the_source_model_gate_is_published_with_the_arms() -> None:
    """Without it a suite whose own grader runs through the same base URL would have
    its judge quietly swapped for the candidate too, and the run would be scoring
    itself with a different model than it thinks."""
    policies = _Policies()
    _gate(_Artifacts(_artifact()), _Sandbox(), policies)(_policy(), "haiku", "cyc-1")
    assert policies.published[0]["sourceModel"] == "claude-opus-4-6"


def test_the_policy_is_withdrawn_after_the_run() -> None:
    policies = _Policies()
    _gate(_Artifacts(_artifact()), _Sandbox(), policies)(_policy(), "haiku", "cyc-1")
    assert policies.withdrawn == 1


def test_the_policy_is_withdrawn_even_when_the_run_explodes() -> None:
    """A crashed run must not leave a gateway rewriting requests for an experiment that
    ended."""

    class _Exploding(_Sandbox):
        @override
        def run(self, request: SandboxLaunchRequest) -> LaunchResult:
            raise RuntimeError("sandbox died")

    policies = _Policies()
    gate = _gate(_Artifacts(_artifact()), _Exploding(), policies)
    with contextlib.suppress(RuntimeError):
        gate(_policy(), "haiku", "cyc-1")
    assert policies.withdrawn == 1


def test_both_arms_are_run_in_the_sandbox() -> None:
    sandbox = _Sandbox()
    _gate(_Artifacts(_artifact()), sandbox, _Policies())(_policy(), "haiku", "cyc-1")
    assert len(sandbox.requests) == 2
    urls = [r.env["ANTHROPIC_BASE_URL"] for r in sandbox.requests]
    assert "/incumbent/anthropic" in urls[0]
    assert "/candidate/anthropic" in urls[1]
    # Same job token addresses both arms.
    assert urls[0].rsplit("/", 2)[0] == urls[1].rsplit("/", 2)[0]


def test_a_failed_suite_run_is_a_non_result_not_a_failing_candidate() -> None:
    outcome = _gate(_Artifacts(_artifact()), _Sandbox(exit_code=1), _Policies())(
        _policy(), "haiku", "cyc-1"
    )
    assert outcome.passed is None
    assert outcome.reason == "dispatch_failed"


# --- the customer's provider key ---------------------------------------------------------


def _keyed_gate(
    policies: _Policies, resolve: Callable[[ProviderKeyRef], str] | None
) -> SandboxEvalGate:
    return SandboxEvalGate(
        artifacts=_Artifacts(_artifact()),  # type: ignore[arg-type]
        sandbox=_Sandbox(),
        policies=policies,
        gateway_url="https://gw.example.com",
        result_url="https://app.example.com/v1/eval_result",
        job_secret="x" * 48,
        margin=Decimal("0.05"),
        resolve_key=resolve,
    )


def test_the_sealed_key_is_published_with_the_arms() -> None:
    """The sandbox holds no credential, so the gateway attaches one on the customer's
    behalf — scoped to this experiment's job token and dropped when it is withdrawn."""
    policies = _Policies()

    def resolve(ref: ProviderKeyRef) -> str:
        return f"sk-{ref.provider}-secret"

    _keyed_gate(policies, resolve)(_policy(), "haiku", "cyc-1")
    assert policies.published[0]["providerKey"] == "sk-anthropic-secret"


def test_no_resolver_publishes_no_key() -> None:
    """A deployment without key resolution publishes a policy with no credential in it
    rather than a null one, so the gateway's ordinary path is untouched."""
    policies = _Policies()
    _keyed_gate(policies, None)(_policy(), "haiku", "cyc-1")
    assert "providerKey" not in policies.published[0]


def test_a_key_for_another_provider_is_not_published() -> None:
    """The arms address one provider. A key for a different one would be a credential
    handed to a party that was never meant to see it."""
    policies = _Policies()
    other = _policy().model_copy(
        update={"provider_key_refs": (ProviderKeyRef(provider="openai", secret_ref="OPENAI"),)}
    )

    def resolve(ref: ProviderKeyRef) -> str:
        return f"sk-{ref.provider}"

    _keyed_gate(policies, resolve)(other, "haiku", "cyc-1")
    assert "providerKey" not in policies.published[0]


def test_an_unresolvable_key_runs_without_one_rather_than_crashing() -> None:
    """The suite then fails to authenticate and says so — a stated non-result the
    customer can act on, rather than an exception that reads as our fault when the real
    problem is a key they need to save."""

    def explode(_ref: ProviderKeyRef) -> str:
        raise KeyError("no active key")

    policies = _Policies()
    outcome = _keyed_gate(policies, explode)(_policy(), "haiku", "cyc-1")
    assert "providerKey" not in policies.published[0]
    assert outcome.evaluated is True  # it ran; the suite's own verdict decides
