"""The autonomous path, wired end to end: a tick that consults the customer's suite.

Proven against real infrastructure once (a real gateway, a really-executing sandbox and
vibechk's own promptfoo suite calling Anthropic). This keeps the wiring honest without
the network: the same objects, assembled the same way, with the two seams that need a
world of their own faked.

The false parity this guards against is the reason it exists. Both arms of that live run
returned 100%, which is exactly what a broken swap looks like — it was only real because
the gateway had a published policy naming the candidate's model. The test below asserts
that policy is published before the run and withdrawn after, because without it the
candidate arm silently serves the incumbent and the suite reports perfect agreement
about nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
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
from valuemaxx.domain.optimization import (
    ApplicationMode,
    OptimizationControlPolicy,
    OptimizationCycle,
    OptimizationCycleState,
    OptimizationObservation,
)
from valuemaxx.eval.runner import LaunchResult
from valuemaxx.optimization.service import OptimizationService
from valuemaxx.server.eval_gate import SandboxEvalGate

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from valuemaxx.domain import EvalRecommendation
    from valuemaxx.eval.sandbox import SandboxLaunchRequest

_TENANT = TenantId(UUID("00000000-0000-4000-8000-000000000001"))
_NOW = datetime(2026, 9, 1, tzinfo=UTC)
_CANDIDATE = "claude-haiku-4-5-20251001"
_INCUMBENT = "claude-opus-4-6"


def _artifact() -> EvalArtifact:
    return EvalArtifact(
        tenant_id=_TENANT,
        call_site_id="cs_filter",
        sprite="vmx-e2e",
        checkpoint="v1",
        egress=EvalEgressTier.GATEWAY_ONLY,
        spec=EvalRunnerSpec(
            command=("bunx", "promptfoo", "eval", "-c", "suite.yaml", "-o", "out.json"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=900,
        ),
        built_at=_NOW,
    )


def _rows(passing: int, total: int) -> str:
    import json

    return json.dumps(
        {
            "results": {
                "results": [
                    {
                        "testCase": {"description": f"c{i}"},
                        "success": i < passing,
                        "gradingResult": {
                            "componentResults": [
                                {"pass": i < passing, "assertion": {"type": "contains"}}
                            ]
                        },
                    }
                    for i in range(total)
                ]
            }
        }
    )


class _Artifacts:
    def get_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> EvalArtifact | None:
        del tenant_id, call_site_id
        return _artifact()


class _Policies:
    """Records publish/withdraw ordering against the runs, which is the whole point."""

    def __init__(self) -> None:
        self.events: list[str] = []
        self.published: list[Mapping[str, object]] = []

    def publish(self, policy: Mapping[str, object]) -> None:
        self.events.append("publish")
        self.published.append(policy)

    def withdraw(self) -> None:
        self.events.append("withdraw")


class _Sandbox:
    def __init__(self, outputs: Sequence[str]) -> None:
        self.outputs = list(outputs)
        self.events: list[str] = []

    def run(self, request: SandboxLaunchRequest) -> LaunchResult:
        del request
        self.events.append("run")
        return LaunchResult(exit_code=0, output=self.outputs.pop(0), timed_out=False)


class _PolicyStore:
    def __init__(self) -> None:
        self.rows: dict[tuple[TenantId, str], OptimizationControlPolicy] = {}

    def upsert(self, tenant_id: TenantId, policy: OptimizationControlPolicy) -> None:
        self.rows[(tenant_id, policy.call_site_id)] = policy

    def get_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> OptimizationControlPolicy | None:
        return self.rows.get((tenant_id, call_site_id))

    def list_for_tenant(self, tenant_id: TenantId) -> list[OptimizationControlPolicy]:
        return [v for (t, _), v in self.rows.items() if t == tenant_id]


class _CycleStore:
    def __init__(self) -> None:
        self.rows: list[OptimizationCycle] = []

    def upsert(self, tenant_id: TenantId, cycle: OptimizationCycle) -> None:
        del tenant_id
        self.rows = [c for c in self.rows if c.id != cycle.id] + [cycle]

    def list_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> list[OptimizationCycle]:
        del tenant_id
        return [c for c in self.rows if c.call_site_id == call_site_id]


def _observation() -> OptimizationObservation:
    return OptimizationObservation(
        event_count=100,
        priced_event_count=100,
        total_cost_usd=Decimal("1.0"),
        cost_complete=True,
        latency_sample_count=100,
        latency_p50_ms=1500.0,
        latency_p95_ms=3000.0,
        latency_p99_ms=3300.0,
        cache_read_tokens=100,
        total_input_tokens=1000,
        baseline_config_identity="a" * 64,
        observed_at=_NOW,
    )


def _recommendation() -> EvalRecommendation:
    from valuemaxx.core import EvalGrade, LabelSource
    from valuemaxx.domain import EvalRecommendation

    return EvalRecommendation(
        tenant_id=_TENANT,
        recommended_model=_CANDIDATE,
        incumbent_model=_INCUMBENT,
        candidate_model=_CANDIDATE,
        grade=EvalGrade.DIRECTIONAL,
        label_source=LabelSource.OUTCOME_LABEL,
        parity_ci95=(Decimal("0.90"), Decimal("1.0")),
        latency_p50_ms=900.0,
        latency_p95_ms=1800.0,
        latency_p99_ms=2000.0,
        incumbent_latency_p50_ms=1500.0,
        incumbent_latency_p95_ms=3000.0,
        incumbent_latency_p99_ms=3300.0,
        max_latency_factor=Decimal("2.0"),
        latency_constraint_met=True,
        experiment_cost_usd=Decimal("0.01"),
        experiment_cost_breakdown={f"anthropic/{_CANDIDATE}": Decimal("0.01")},
        decision_reason="cheaper_and_non_inferior",
        sample_disagreements=(),
        gap_distribution={},
        pareto_frontier=(),
        methodology="replay",
        candidate_trials=(),
    )


def _policy() -> OptimizationControlPolicy:
    return OptimizationControlPolicy(
        tenant_id=_TENANT,
        id="p1",
        call_site_id="cs_filter",
        incumbent_model=_INCUMBENT,
        enabled=True,
        mode=ApplicationMode.APPROVE,
        provider_key_refs=(ProviderKeyRef(provider="anthropic", secret_ref="ANTHROPIC_API_KEY"),),
        minimum_new_calls=10,
        cooldown_hours=1,
        max_latency_factor=Decimal("2.0"),
        max_candidates=3,
        customer_evals_enabled=True,
        updated_at=_NOW,
    )


def _tick(sandbox: _Sandbox, policies: _Policies) -> OptimizationCycle:
    gate = SandboxEvalGate(
        artifacts=_Artifacts(),  # type: ignore[arg-type]
        sandbox=sandbox,
        policies=policies,
        gateway_url="https://gw.example.com",
        result_url="https://app.example.com/v1/eval_result",
        job_secret="e" * 48,
        margin=Decimal("0.10"),
    )
    service = OptimizationService(
        findings=None,
        frontiers=None,
        deployments=None,
        policies=_PolicyStore(),  # type: ignore[arg-type]
        cycles=_CycleStore(),  # type: ignore[arg-type]
        observe=lambda _t, _p, _at: _observation(),
        run_automatic=lambda _p: _recommendation(),
        run_customer_eval=gate,
        catalog_revision="cat-1",
        price_revision="pr-1",
        clock=lambda: _NOW,
        cycle_id=lambda: "cycle-e2e",
    )
    service.save_control_policy(tenant_id=_TENANT, policy=_policy())
    return service.tick(tenant_id=_TENANT, call_site_id="cs_filter")


def test_a_tick_runs_the_customer_suite_and_keeps_a_clearing_candidate() -> None:
    """The whole autonomous path: observe, pick a candidate, run their own suite
    against it in a sandbox, and stand by the recommendation when it clears."""
    sandbox = _Sandbox([_rows(4, 4), _rows(4, 4)])
    cycle = _tick(sandbox, _Policies())

    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.recommended_model == _CANDIDATE
    assert cycle.eval_gate is not None
    assert cycle.eval_gate.passed is True
    assert cycle.eval_gate.paired_cases == 4


def test_the_arms_are_published_before_they_run_and_withdrawn_after() -> None:
    """Ordering, not bookkeeping. An arm that runs before its policy is published is
    served the INCUMBENT, and two identical arms report a flawless parity about
    nothing — the exact false result the live run had to be checked against."""
    sandbox = _Sandbox([_rows(4, 4), _rows(4, 4)])
    policies = _Policies()
    _tick(sandbox, policies)

    assert policies.events == ["publish", "withdraw"]
    assert sandbox.events == ["run", "run"]
    published = policies.published[0]
    arms = published["arms"]
    assert isinstance(arms, list)
    assert arms[1] == {"variant": "candidate", "patch": {"model": _CANDIDATE}}
    assert published["sourceModel"] == _INCUMBENT


def test_a_candidate_the_suite_rejects_is_not_recommended() -> None:
    """Prod replay liked it; their own tests did not. Both gates, or neither."""
    sandbox = _Sandbox([_rows(4, 4), _rows(1, 4)])
    cycle = _tick(sandbox, _Policies())

    assert cycle.recommended_model is None
    assert cycle.decision_reason == "customer_eval_gate: below_margin"
    # Still COMPLETED, and prod replay's finding is still recorded: the candidate was
    # evaluated, it just did not clear the second gate.
    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.recommendation is not None


def test_a_sandbox_that_cannot_be_reached_withholds_rather_than_fails() -> None:
    """Reproduces the live negative run: an unreachable sandbox left the cycle
    COMPLETED with no recommendation and a reason naming the gate."""

    class _Unreachable(_Sandbox):
        @override
        def run(self, request: SandboxLaunchRequest) -> LaunchResult:
            raise ConnectionRefusedError("sandbox is down")

    cycle = _tick(_Unreachable([]), _Policies())

    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.recommended_model is None
    assert "gate_error" in cycle.decision_reason
    assert cycle.eval_gate is not None
    assert cycle.eval_gate.passed is None


@pytest.mark.parametrize(("passing", "expected"), [(4, True), (3, False)])
def test_the_margin_is_where_the_line_sits(passing: int, expected: bool) -> None:
    """A 10% margin on four cases: 4/4 clears, 3/4 (a 25% drop) does not."""
    cycle = _tick(_Sandbox([_rows(4, 4), _rows(passing, 4)]), _Policies())
    assert cycle.eval_gate is not None
    assert cycle.eval_gate.passed is expected
