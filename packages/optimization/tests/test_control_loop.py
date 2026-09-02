"""Durable continuous-control decisions over one stable call-site configuration."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from typing_extensions import override
from valuemaxx.core import EvalGrade, LabelSource, TenantId
from valuemaxx.domain import ProviderKeyRef
from valuemaxx.domain.eval import EvalGateOutcome
from valuemaxx.domain.eval.models import EvalRecommendation
from valuemaxx.domain.optimization import (
    ApplicationMode,
    OptimizationControlPolicy,
    OptimizationCycle,
    OptimizationCycleState,
    OptimizationObservation,
    OptimizationTrigger,
)
from valuemaxx.domain.optimization_repositories import (
    OptimizationCycleRepository,
    OptimizationPolicyRepository,
)
from valuemaxx.optimization.service import OptimizationService

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

TENANT = TenantId(UUID("33333333-3333-3333-3333-333333333333"))
NOW = datetime(2026, 8, 27, 12, tzinfo=UTC)


class Policies(OptimizationPolicyRepository):
    def __init__(self) -> None:
        self.rows: dict[tuple[TenantId, str], OptimizationControlPolicy] = {}

    @override
    def upsert(self, tenant_id: TenantId, policy: OptimizationControlPolicy) -> None:
        self.rows[(tenant_id, policy.call_site_id)] = policy

    @override
    def get_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> OptimizationControlPolicy | None:
        return self.rows.get((tenant_id, call_site_id))

    @override
    def list_for_tenant(self, tenant_id: TenantId) -> Sequence[OptimizationControlPolicy]:
        return [policy for (scope, _), policy in self.rows.items() if scope == tenant_id]


class Cycles(OptimizationCycleRepository):
    def __init__(self) -> None:
        self.rows: list[OptimizationCycle] = []

    @override
    def upsert(self, tenant_id: TenantId, cycle: OptimizationCycle) -> None:
        assert tenant_id == cycle.tenant_id
        self.rows = [row for row in self.rows if row.id != cycle.id]
        self.rows.append(cycle)

    @override
    def get_latest(self, tenant_id: TenantId, call_site_id: str) -> OptimizationCycle | None:
        rows = list(self.list_for_call_site(tenant_id, call_site_id))
        return rows[-1] if rows else None

    @override
    def list_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[OptimizationCycle]:
        return sorted(
            (
                row
                for row in self.rows
                if row.tenant_id == tenant_id and row.call_site_id == call_site_id
            ),
            key=lambda row: (row.checked_at, row.id),
        )


def _policy(*, minimum_new_calls: int = 20) -> OptimizationControlPolicy:
    return OptimizationControlPolicy(
        tenant_id=TENANT,
        id="policy-form-agent",
        call_site_id="agent.form",
        incumbent_model="deepseek-v4-pro",
        enabled=True,
        mode=ApplicationMode.APPROVE,
        provider_key_refs=(ProviderKeyRef(provider="deepseek", secret_ref="DEEPSEEK_API_KEY"),),
        minimum_new_calls=minimum_new_calls,
        cooldown_hours=168,
        max_latency_factor=Decimal("1.05"),
        max_candidates=3,
        criterion="preserve form behavior",
        updated_at=NOW,
    )


def _observation(count: int) -> OptimizationObservation:
    return OptimizationObservation(
        event_count=count,
        priced_event_count=count,
        total_cost_usd=Decimal("0.004225"),
        cost_complete=count > 0,
        latency_sample_count=count,
        latency_p50_ms=2774 if count else None,
        latency_p95_ms=5183.6 if count else None,
        latency_p99_ms=5582.32 if count else None,
        cache_read_tokens=100,
        total_input_tokens=1000,
        baseline_config_identity="a" * 64,
        observed_at=NOW,
    )


def _recommendation() -> EvalRecommendation:
    return EvalRecommendation(
        tenant_id=TENANT,
        recommended_model=None,
        incumbent_model="deepseek-v4-pro",
        candidate_model="deepseek-v4-flash",
        grade=EvalGrade.DIRECTIONAL,
        label_source=LabelSource.OUTCOME_LABEL,
        parity_ci95=(Decimal("0.4385"), Decimal("1.0000")),
        latency_p50_ms=2119.0695,
        latency_p95_ms=31936.7596,
        latency_p99_ms=34587.221,
        incumbent_latency_p50_ms=2774,
        incumbent_latency_p95_ms=5183.6,
        incumbent_latency_p99_ms=5582.32,
        max_latency_factor=Decimal("1.05"),
        latency_constraint_met=False,
        experiment_cost_usd=Decimal("0.001311"),
        experiment_cost_breakdown={"deepseek/deepseek-v4-flash": Decimal("0.001311")},
        experiment_cost_complete=True,
        experiment_cost_note="candidate replay calls; judge excluded",
        case_count=3,
        parity=Decimal("1"),
        incumbent_observed_usd=Decimal("0.004225"),
        candidate_repriced_usd=Decimal("0.001441"),
        estimated_savings_usd=Decimal("0.002784"),
        decision_reason="latency_above_limit",
        sample_disagreements=(),
        gap_distribution={},
        pareto_frontier=(),
        methodology="measured",
    )


def _service(
    *,
    count: int,
    runner: Callable[[OptimizationControlPolicy], EvalRecommendation | None] | None = None,
) -> tuple[OptimizationService, Policies, Cycles]:
    policies, cycles = Policies(), Cycles()
    service = OptimizationService(
        findings=None,
        frontiers=None,
        deployments=None,
        policies=policies,
        cycles=cycles,
        observe=lambda _tenant, _policy, _at: _observation(count),
        run_automatic=runner,
        catalog_revision="catalog-1",
        clock=lambda: NOW,
        cycle_id=lambda: "cycle-1",
    )
    service.save_control_policy(tenant_id=TENANT, policy=_policy())
    return service, policies, cycles


def test_tick_records_no_action_when_evidence_is_below_policy_floor() -> None:
    called = False

    def run(_policy: OptimizationControlPolicy) -> EvalRecommendation | None:
        nonlocal called
        called = True
        return _recommendation()

    service, _, cycles = _service(count=3, runner=run)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert cycle.state is OptimizationCycleState.NO_ACTION
    assert cycle.decision_reason == "insufficient_new_evidence"
    assert called is False
    assert cycles.get_latest(TENANT, "agent.form") == cycle


def test_repeated_scheduled_no_action_updates_one_rolling_row() -> None:
    service, _, cycles = _service(count=3)
    first = service.tick(tenant_id=TENANT, call_site_id="agent.form")
    service.clock = lambda: NOW + timedelta(minutes=5)
    service.cycle_id = lambda: "unused-new-id"

    second = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert second.id == first.id
    assert second.checked_at == NOW + timedelta(minutes=5)
    assert len(cycles.list_for_call_site(TENANT, "agent.form")) == 1


def test_idempotent_policy_save_repairs_future_timestamp_without_triggering_change() -> None:
    service, _, _ = _service(count=20)
    service.tick(tenant_id=TENANT, call_site_id="agent.form", force=True)
    future = _policy().model_copy(update={"updated_at": NOW + timedelta(hours=5)})
    assert service.policies is not None
    service.policies.upsert(TENANT, future)

    repaired = service.save_control_policy(tenant_id=TENANT, policy=_policy())

    assert repaired.updated_at == NOW
    service.clock = lambda: NOW + timedelta(hours=1)
    service.cycle_id = lambda: "cycle-2"
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")
    assert cycle.trigger is None
    assert cycle.decision_reason == "insufficient_new_evidence"


def test_semantic_policy_revision_triggers_when_guardrails_change() -> None:
    def run(_policy: OptimizationControlPolicy) -> EvalRecommendation:
        return _recommendation()

    service, _, _ = _service(count=20, runner=run)
    first = service.tick(tenant_id=TENANT, call_site_id="agent.form", force=True)
    service.clock = lambda: NOW + timedelta(hours=1)
    service.cycle_id = lambda: "cycle-2"
    changed = _policy().model_copy(update={"max_latency_factor": Decimal("1.01")})
    service.save_control_policy(tenant_id=TENANT, policy=changed)

    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert first.policy_revision != cycle.policy_revision
    assert cycle.trigger is OptimizationTrigger.POLICY_CHANGED


def test_forced_tick_runs_eval_and_retains_complete_report() -> None:
    def run(_policy: OptimizationControlPolicy) -> EvalRecommendation:
        return _recommendation()

    service, _, _ = _service(count=13, runner=run)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form", force=True)

    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.trigger is OptimizationTrigger.MANUAL
    assert cycle.candidate_model == "deepseek-v4-flash"
    assert cycle.decision_reason == "latency_above_limit"
    assert cycle.recommendation is not None
    assert cycle.recommendation.case_count == 3
    assert cycle.recommendation.latency_p50_ms == 2119.0695
    assert cycle.experiment_cost_usd == Decimal("0.001311")
    assert cycle.observation is not None
    assert cycle.observation.latency_p50_ms == 2774


def test_new_evidence_after_completed_cycle_triggers_only_after_cooldown() -> None:
    def run(_policy: OptimizationControlPolicy) -> EvalRecommendation:
        return _recommendation()

    service, _, cycles = _service(count=20, runner=run)
    first = service.tick(tenant_id=TENANT, call_site_id="agent.form", force=True)
    assert first.state is OptimizationCycleState.COMPLETED

    service.observe = lambda _tenant, _policy, _at: _observation(40)
    service.clock = lambda: NOW + timedelta(hours=24)
    service.cycle_id = lambda: "cycle-2"
    held = service.tick(tenant_id=TENANT, call_site_id="agent.form")
    assert held.state is OptimizationCycleState.NO_ACTION
    assert held.decision_reason == "cooldown_active"

    service.clock = lambda: NOW + timedelta(hours=169)
    service.cycle_id = lambda: "cycle-3"
    triggered = service.tick(tenant_id=TENANT, call_site_id="agent.form")
    assert triggered.trigger is OptimizationTrigger.NEW_EVIDENCE
    assert triggered.new_event_count == 20
    assert len(cycles.list_for_call_site(TENANT, "agent.form")) == 3


def test_material_incumbent_latency_regression_bypasses_cooldown() -> None:
    def run(_policy: OptimizationControlPolicy) -> EvalRecommendation:
        return _recommendation()

    service, _, _ = _service(count=20, runner=run)
    service.tick(tenant_id=TENANT, call_site_id="agent.form", force=True)
    degraded = _observation(21).model_copy(
        update={"latency_p95_ms": 7000.0, "latency_p99_ms": 8000.0}
    )
    service.observe = lambda _tenant, _policy, _at: degraded
    service.clock = lambda: NOW + timedelta(hours=1)
    service.cycle_id = lambda: "cycle-2"

    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert cycle.trigger is OptimizationTrigger.PERFORMANCE_REGRESSION
    assert cycle.state is OptimizationCycleState.COMPLETED


def test_pricebook_change_is_a_distinct_trigger_after_cooldown() -> None:
    def run(_policy: OptimizationControlPolicy) -> EvalRecommendation:
        return _recommendation()

    service, _, _ = _service(count=20, runner=run)
    service.tick(tenant_id=TENANT, call_site_id="agent.form", force=True)
    service.clock = lambda: NOW + timedelta(hours=169)
    service.cycle_id = lambda: "cycle-2"
    service.price_revision = "prices-2"

    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert cycle.trigger is OptimizationTrigger.PRICE_CHANGED


# ------------------------------------------------- the customer-eval gate


def _eval_service(
    *,
    evals_on: bool,
    gate: Callable[[OptimizationControlPolicy, str, str], EvalGateOutcome] | None = None,
) -> tuple[OptimizationService, Cycles]:
    policies, cycles = Policies(), Cycles()
    service = OptimizationService(
        findings=None,
        frontiers=None,
        deployments=None,
        policies=policies,
        cycles=cycles,
        observe=lambda _tenant, _policy, _at: _observation(50),
        run_automatic=lambda _policy: _recommended(),
        run_customer_eval=gate,
        catalog_revision="catalog-1",
        clock=lambda: NOW,
        cycle_id=lambda: "cycle-1",
    )
    policy = _policy().model_copy(update={"customer_evals_enabled": evals_on})
    service.save_control_policy(tenant_id=TENANT, policy=policy)
    return service, cycles


def _recommended() -> EvalRecommendation:
    """A candidate prod replay actually cleared. The shared `_recommendation` fixture
    is a REJECTED one (`recommended_model=None`), and the eval gate deliberately never
    runs on those — there is no point spending a suite run on a config the first gate
    already turned down."""
    return _recommendation().model_copy(
        update={"recommended_model": "deepseek-v4-flash", "latency_constraint_met": True}
    )


def _passed() -> EvalGateOutcome:
    return EvalGateOutcome(evaluated=True, passed=True, reason="within_margin", paired_cases=4)


def test_a_triggered_cycle_asks_the_customer_suite_about_the_candidate() -> None:
    """The gate is asked about a SPECIFIC candidate, which is why it runs after the
    prod-replay pass that produces one rather than before it."""
    seen: list[tuple[str, str, str]] = []

    def gate(policy: OptimizationControlPolicy, candidate: str, cycle_id: str) -> EvalGateOutcome:
        seen.append((policy.call_site_id, candidate, cycle_id))
        return _passed()

    service, _ = _eval_service(evals_on=True, gate=gate)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert len(seen) == 1
    call_site, candidate, cycle_id = seen[0]
    assert (call_site, cycle_id) == ("agent.form", "cycle-1")
    assert candidate  # the model prod replay recommended, not the incumbent
    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.eval_gate is not None
    assert cycle.eval_gate.passed is True
    assert cycle.recommended_model is not None


def test_the_suite_is_not_consulted_when_the_gate_is_off() -> None:
    seen: list[str] = []
    service, _ = _eval_service(
        evals_on=False,
        gate=lambda _policy, candidate, _cycle: seen.append(candidate) or _passed(),
    )
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")
    assert seen == []
    assert cycle.eval_gate is None
    assert cycle.recommended_model is not None


def test_a_candidate_the_suite_rejects_is_not_recommended() -> None:
    """A cheaper model prod replay liked and the customer's own tests did not is not a
    model to recommend. Both gates, or neither."""
    rejected = EvalGateOutcome(evaluated=True, passed=False, reason="below_margin", paired_cases=10)
    service, _ = _eval_service(evals_on=True, gate=lambda _p, _c, _i: rejected)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert cycle.recommended_model is None
    assert cycle.decision_reason == "customer_eval_gate: below_margin"
    # The cycle still COMPLETED and still carries what prod replay found: the candidate
    # was evaluated, it just did not clear the second gate.
    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.recommendation is not None


def test_a_gate_that_could_not_run_blocks_rather_than_passes() -> None:
    """ "We could not check your suite" is not grounds to switch a customer's model."""
    unknown = EvalGateOutcome(evaluated=False, passed=None, reason="timed_out")
    service, _ = _eval_service(evals_on=True, gate=lambda _p, _c, _i: unknown)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert cycle.recommended_model is None
    assert cycle.decision_reason == "customer_eval_gate: timed_out"


def test_a_raising_gate_does_not_fail_the_cycle() -> None:
    """The eval gate is an ADDITION. If its infrastructure failure failed the whole
    cycle, turning evals on could only ever lose a team the savings the prod-replay
    gate had already earned - so enabling a second gate would be a downgrade.

    It still blocks the recommendation: a suite we could not run cleared nothing.
    """

    def explode(
        _policy: OptimizationControlPolicy, _candidate: str, _cycle_id: str
    ) -> EvalGateOutcome:
        raise RuntimeError("the sandbox is down")

    service, _ = _eval_service(evals_on=True, gate=explode)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.recommendation is not None
    assert cycle.eval_gate is not None
    assert cycle.eval_gate.passed is None
    assert "gate_error" in cycle.decision_reason
    assert cycle.recommended_model is None


def test_a_gate_that_was_asked_for_but_cannot_run_still_blocks() -> None:
    """The customer turned evals ON and this deployment has no executor. Recommending
    on prod replay alone would change someone's model after they asked us to check
    their own tests first, with nothing saying we never did.

    This used to return None and proceed, which disagreed with the "no suite was
    uploaded" path about the identical intent.
    """
    service, _ = _eval_service(evals_on=True, gate=None)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")

    assert cycle.state is OptimizationCycleState.COMPLETED
    assert cycle.recommended_model is None
    assert cycle.eval_gate is not None
    assert cycle.eval_gate.passed is None
    assert cycle.decision_reason == (
        "customer_eval_gate: eval_gate_not_configured_in_this_deployment"
    )


def test_evals_off_means_the_gate_is_never_consulted() -> None:
    """The one case that still returns None: nobody asked, so nothing is withheld."""
    service, _ = _eval_service(evals_on=False, gate=None)
    cycle = service.tick(tenant_id=TENANT, call_site_id="agent.form")
    assert cycle.eval_gate is None
    assert cycle.recommended_model is not None
