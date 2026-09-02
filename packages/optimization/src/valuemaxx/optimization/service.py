"""Store-agnostic orchestration for optimization operations."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from valuemaxx.domain.eval import EvalGateOutcome
from valuemaxx.optimization.frontier import build_frontier
from valuemaxx.optimization.linter import lint_traffic
from valuemaxx.optimization.ramp import next_ramp_percentage, ramp_stage_is_complete
from valuemaxx.optimization.search import prefilter_by_cost, successive_halving

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime

    from valuemaxx.core import TenantId
    from valuemaxx.domain import EvalRecommendation
    from valuemaxx.domain.optimization import (
        ApplicationPolicy,
        CandidateMetrics,
        FrontierEntry,
        LinterFinding,
        OptimizationConfig,
        OptimizationConstraints,
        OptimizationControlPolicy,
        OptimizationCycle,
        OptimizationDeployment,
        OptimizationObservation,
    )
    from valuemaxx.domain.optimization_repositories import (
        DeploymentRepository,
        FindingRepository,
        FrontierRepository,
        OptimizationCycleRepository,
        OptimizationPolicyRepository,
    )
    from valuemaxx.optimization.frontier import FrontierCandidate
    from valuemaxx.optimization.linter import TrafficCall
    from valuemaxx.optimization.search import HalvingResult, SearchCandidate, StageEvaluator


_LOG = logging.getLogger(__name__)


@dataclass(slots=True)
class OptimizationService:
    """Coordinates pure algorithms through tenant-scoped repository ports."""

    findings: FindingRepository | None
    frontiers: FrontierRepository | None
    deployments: DeploymentRepository | None
    policies: OptimizationPolicyRepository | None = None
    cycles: OptimizationCycleRepository | None = None
    observe: (
        Callable[[TenantId, OptimizationControlPolicy, datetime], OptimizationObservation] | None
    ) = None
    run_automatic: Callable[[OptimizationControlPolicy], EvalRecommendation | None] | None = None
    #: Runs the customer's own suite against one candidate and returns the verdict.
    #: Injected, because it needs a sandbox executor the pure service must not import.
    #: Takes the candidate model because the suite is asked about a specific config.
    run_customer_eval: Callable[[OptimizationControlPolicy, str, str], EvalGateOutcome] | None = (
        None
    )
    """Start the customer's own eval suite in THEIR CI for this cycle.

    Injected, and allowed to be absent. The suite runs where their code and secrets
    are, so it cannot be awaited here — its verdict arrives later through
    `record_eval_run`, and until it does the cycle carries only the prod-replay result.
    """

    count_call_site_events: Callable[[TenantId, str], int] | None = None
    """Cumulative event count for one call site, the ramp's traffic gate.

    Deliberately narrower than `observe`: a deployment can exist at a call site with no
    continuous-control policy, and making the ramp depend on one would stall it at the
    first stage with nothing to show why.
    """
    catalog_revision: str = "unknown"
    price_revision: str = "unknown"
    clock: Callable[[], datetime] | None = None
    cycle_id: Callable[[], str] | None = None

    def lint_call_site(
        self, *, tenant_id: TenantId, call_site_id: str, calls: Sequence[TrafficCall]
    ) -> tuple[LinterFinding, ...]:
        found = lint_traffic(tenant_id=tenant_id, call_site_id=call_site_id, calls=calls)
        if self.findings is None:
            raise RuntimeError("finding repository is not configured")
        for finding in found:
            self.findings.upsert(tenant_id, finding)
        return found

    def search(
        self,
        *,
        incumbent_cost: Decimal,
        candidates: Sequence[SearchCandidate],
        evaluate: StageEvaluator,
        minimum_savings: Decimal = Decimal("0.05"),
    ) -> HalvingResult:
        eligible = prefilter_by_cost(
            incumbent_cost=incumbent_cost,
            candidates=candidates,
            minimum_savings=minimum_savings,
        )
        return successive_halving(eligible, evaluate=evaluate)

    def evaluate_frontier(
        self,
        *,
        tenant_id: TenantId,
        call_site_id: str,
        baseline: CandidateMetrics,
        constraints: OptimizationConstraints,
        candidates: Sequence[FrontierCandidate],
    ) -> tuple[FrontierEntry, ...]:
        entries = build_frontier(baseline=baseline, constraints=constraints, candidates=candidates)
        if self.frontiers is None:
            raise RuntimeError("frontier repository is not configured")
        self.frontiers.replace_for_call_site(tenant_id, call_site_id, entries)
        return entries

    def get_frontier(self, *, tenant_id: TenantId, call_site_id: str) -> tuple[FrontierEntry, ...]:
        if self.frontiers is None:
            raise RuntimeError("frontier repository is not configured")
        return tuple(self.frontiers.list_for_call_site(tenant_id, call_site_id))

    def authorize_deployment(
        self,
        *,
        tenant_id: TenantId,
        deployment_id: str,
        policy: ApplicationPolicy,
        source_config_identity: str,
        target_config: OptimizationConfig,
        authorized_by: str,
        authorized_at: datetime,
    ) -> OptimizationDeployment:
        """Persist a deployment only through the core's explicit opt-in invariant."""
        from valuemaxx.domain.optimization import OptimizationDeployment

        if self.deployments is None:
            raise RuntimeError("deployment repository is not configured")
        deployment = OptimizationDeployment(
            tenant_id=tenant_id,
            id=deployment_id,
            policy=policy,
            source_config_identity=source_config_identity,
            target_config=target_config,
            authorized_by=authorized_by,
            authorized_at=authorized_at,
        )
        self.deployments.upsert(tenant_id, deployment)
        return deployment

    def get_active_deployment(
        self, *, tenant_id: TenantId, call_site_id: str
    ) -> OptimizationDeployment | None:
        """Return the live deployment, advancing its ramp if the stage has completed.

        The ramp advances here because there is no scheduler: this read is the one the
        gateway already makes to learn its rollout percentage, so the rollout progresses
        as traffic flows, which is the same thing the traffic gate measures. With no
        observation seam wired the read still works and the ramp simply holds.
        """
        if self.deployments is None:
            raise RuntimeError("deployment repository is not configured")
        active = self.deployments.get_active(tenant_id, call_site_id)
        if active is None:
            return None
        return self._advance_ramp(tenant_id=tenant_id, deployment=active)

    def _advance_ramp(
        self, *, tenant_id: TenantId, deployment: OptimizationDeployment
    ) -> OptimizationDeployment:
        if self.deployments is None or self.count_call_site_events is None or self.clock is None:
            return deployment
        target = next_ramp_percentage(deployment.ramp_percentage)
        if target is None:
            return deployment
        now = self.clock()
        entered_at = deployment.ramp_entered_at
        if entered_at is None:
            entered_at = deployment.authorized_at
        event_count = self.count_call_site_events(tenant_id, deployment.policy.call_site_id)
        complete = ramp_stage_is_complete(
            entered_at=entered_at,
            entered_event_count=deployment.ramp_entered_event_count,
            min_minutes=deployment.policy.ramp_stage_min_minutes,
            min_requests=deployment.policy.ramp_stage_min_requests,
            now=now,
            event_count=event_count,
        )
        if not complete:
            return deployment
        advanced = deployment.model_copy(
            update={
                "ramp_percentage": target,
                "ramp_entered_at": now,
                "ramp_entered_event_count": event_count,
            }
        )
        self.deployments.upsert(tenant_id, advanced)
        return advanced

    def list_deployments(
        self, *, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[OptimizationDeployment]:
        """Return the call site's deployment history, newest authorization first."""
        if self.deployments is None:
            raise RuntimeError("deployment repository is not configured")
        return self.deployments.list_for_call_site(tenant_id, call_site_id)

    def stop_deployments(
        self,
        *,
        tenant_id: TenantId,
        call_site_id: str,
        stopped_by: str,
        reason: str,
        stopped_at: datetime | None = None,
    ) -> Sequence[OptimizationDeployment]:
        """Return a call site to its baseline by stopping EVERY live deployment.

        Stopping only the newest one does not mean baseline: `get_active` resolves to
        the newest row that is not stopped, so the call site would silently fall back
        to whichever optimizer config preceded it.
        """
        if self.deployments is None:
            raise RuntimeError("deployment repository is not configured")
        live = [
            row
            for row in self.deployments.list_for_call_site(tenant_id, call_site_id)
            if not row.kill_switch_active
        ]
        if not live:
            raise ValueError(f"no active deployment for call site {call_site_id!r}")
        at = stopped_at if stopped_at is not None else self.control_time()
        stopped = [
            row.model_copy(
                update={
                    "kill_switch_active": True,
                    "stopped_by": stopped_by,
                    "stopped_at": at,
                    "stop_reason": reason,
                }
            )
            for row in live
        ]
        for row in stopped:
            self.deployments.upsert(tenant_id, row)
        return stopped

    def save_control_policy(
        self, *, tenant_id: TenantId, policy: OptimizationControlPolicy
    ) -> OptimizationControlPolicy:
        """Create or replace the explicit continuous-control policy for a call site."""
        if self.policies is None:
            raise RuntimeError("optimization policy repository is not configured")
        if tenant_id != policy.tenant_id:
            raise ValueError("policy tenant does not match repository tenant")
        now = self.control_time()
        existing = self.policies.get_for_call_site(tenant_id, policy.call_site_id)
        same_configuration = existing is not None and existing.model_dump(
            exclude={"updated_at"}
        ) == policy.model_dump(exclude={"updated_at"})
        if same_configuration and existing is not None:
            # Idempotent onboarding/dashboard submissions are not policy changes. Also
            # repair a legacy/future client timestamp without creating a fresh trigger.
            latest = (
                self.cycles.get_latest(tenant_id, policy.call_site_id)
                if self.cycles is not None
                else None
            )
            repaired_at = existing.updated_at
            if repaired_at > now:
                repaired_at = latest.checked_at if latest is not None else now
            stored = existing.model_copy(update={"updated_at": repaired_at})
            if (
                latest is not None
                and self.cycles is not None
                and latest.policy_revision == "unknown"
            ):
                self.cycles.upsert(
                    tenant_id,
                    latest.model_copy(update={"policy_revision": _policy_revision(stored)}),
                )
        else:
            stored = policy.model_copy(update={"updated_at": now})
        self.policies.upsert(tenant_id, stored)
        return stored

    def control_time(self) -> datetime:
        """Return the injected control-plane clock for server-owned policy timestamps."""
        if self.clock is None:
            raise RuntimeError("continuous optimization clock is not configured")
        return self.clock()

    def get_control_policy(
        self, *, tenant_id: TenantId, call_site_id: str
    ) -> OptimizationControlPolicy | None:
        if self.policies is None:
            raise RuntimeError("optimization policy repository is not configured")
        return self.policies.get_for_call_site(tenant_id, call_site_id)

    def list_control_policies(
        self, *, tenant_id: TenantId
    ) -> tuple[OptimizationControlPolicy, ...]:
        if self.policies is None:
            raise RuntimeError("optimization policy repository is not configured")
        return tuple(self.policies.list_for_tenant(tenant_id))

    def list_control_cycles(
        self, *, tenant_id: TenantId, call_site_id: str
    ) -> tuple[OptimizationCycle, ...]:
        if self.cycles is None:
            raise RuntimeError("optimization cycle repository is not configured")
        return tuple(self.cycles.list_for_call_site(tenant_id, call_site_id))

    def _customer_eval_gate(
        self,
        policy: OptimizationControlPolicy,
        recommendation: EvalRecommendation | None,
        *,
        cycle_id: str,
    ) -> EvalGateOutcome | None:
        """Ask the customer's own suite about this cycle's candidate.

        Returns ``None`` only when the gate was never ASKED FOR — evals off, or no
        candidate to ask about — which is a different fact from a gate that was asked
        for and could not run. The latter returns a blocking non-result instead.

        A raising runner becomes a non-result rather than an exception. The gate is an
        ADDITION to prod replay, and letting its infrastructure failure crash the whole
        cycle would mean turning evals on could only ever lose a team the savings the
        first gate had already earned. It still BLOCKS the recommendation, because a
        suite we could not run has not cleared anything.
        """
        if not policy.customer_evals_enabled:
            # Never consulted, and correctly so: nobody asked for this gate.
            return None
        if self.run_customer_eval is None:
            # But they DID ask, and this deployment has no way to run it. Silently
            # falling back to prod replay alone would recommend a model change to
            # someone who asked us to check their own tests first, with nothing saying
            # we never did. This is the same fact as "no suite was uploaded", which
            # already blocks, and the two must not disagree about the same intent.
            return EvalGateOutcome(
                evaluated=False,
                passed=None,
                reason="eval_gate_not_configured_in_this_deployment",
            )
        candidate = recommendation.recommended_model if recommendation is not None else None
        if candidate is None:
            return None
        try:
            return self.run_customer_eval(policy, candidate, cycle_id)
        except Exception as exc:
            _LOG.warning(
                "customer eval gate failed for call site %s; reporting a non-result "
                "rather than failing the candidate",
                policy.call_site_id,
                exc_info=True,
            )
            return EvalGateOutcome(
                evaluated=False, passed=None, reason=f"gate_error: {type(exc).__name__}: {exc}"
            )

    def tick(
        self, *, tenant_id: TenantId, call_site_id: str, force: bool = False
    ) -> OptimizationCycle:
        """Observe one call site and run an automatic eval only when evidence warrants it."""
        from datetime import timedelta

        from valuemaxx.domain.optimization import (
            OptimizationCycle,
            OptimizationCycleState,
            OptimizationTrigger,
        )

        if self.policies is None or self.cycles is None:
            raise RuntimeError("continuous optimization repositories are not configured")
        if self.observe is None or self.clock is None or self.cycle_id is None:
            raise RuntimeError("continuous optimization runtime is not configured")
        policy = self.policies.get_for_call_site(tenant_id, call_site_id)
        if policy is None:
            raise ValueError(f"no optimization policy for call site {call_site_id!r}")

        now = self.clock()
        observation = self.observe(tenant_id, policy, now)
        policy_revision = _policy_revision(policy)
        history = self.cycles.list_for_call_site(tenant_id, call_site_id)
        previous = next((item for item in reversed(history) if item.trigger is not None), None)
        prior_count = previous.observed_event_count if previous is not None else 0
        new_count = max(0, observation.event_count - prior_count)

        trigger: OptimizationTrigger | None = None
        reason: str | None = None
        if not policy.enabled:
            reason = "policy_disabled"
        elif force:
            trigger = OptimizationTrigger.MANUAL
        elif previous is None:
            if observation.event_count >= policy.minimum_new_calls:
                trigger = OptimizationTrigger.INITIAL_EVIDENCE
            else:
                reason = "insufficient_new_evidence"
        elif previous.policy_revision != policy_revision:
            trigger = OptimizationTrigger.POLICY_CHANGED
        elif (
            previous.baseline_config_identity is not None
            and observation.baseline_config_identity is not None
            and previous.baseline_config_identity != observation.baseline_config_identity
        ):
            trigger = OptimizationTrigger.BASELINE_CHANGED
        elif previous.catalog_revision != self.catalog_revision:
            trigger = OptimizationTrigger.CATALOG_CHANGED
        elif previous.price_revision != self.price_revision:
            trigger = OptimizationTrigger.PRICE_CHANGED
        elif _performance_regressed(
            previous.observation,
            observation,
            factor=policy.performance_regression_factor,
        ):
            trigger = OptimizationTrigger.PERFORMANCE_REGRESSION
        elif new_count >= policy.minimum_new_calls:
            trigger = OptimizationTrigger.NEW_EVIDENCE
        else:
            reason = "insufficient_new_evidence"

        if (
            trigger is not None
            and trigger
            not in {
                OptimizationTrigger.MANUAL,
                OptimizationTrigger.POLICY_CHANGED,
                OptimizationTrigger.BASELINE_CHANGED,
                OptimizationTrigger.PERFORMANCE_REGRESSION,
            }
            and previous is not None
            and previous.completed_at is not None
            and now < previous.completed_at + timedelta(hours=policy.cooldown_hours)
        ):
            trigger = None
            reason = "cooldown_active"

        latest = history[-1] if history else None
        # Scheduled checks can be frequent. Keep one rolling no-action row between
        # material decisions instead of manufacturing unbounded heartbeat history.
        current_cycle_id = (
            latest.id
            if trigger is None
            and latest is not None
            and latest.state is OptimizationCycleState.NO_ACTION
            else self.cycle_id()
        )
        if trigger is None:
            cycle = OptimizationCycle(
                tenant_id=tenant_id,
                id=current_cycle_id,
                policy_id=policy.id,
                policy_revision=policy_revision,
                call_site_id=call_site_id,
                state=OptimizationCycleState.NO_ACTION,
                observed_event_count=observation.event_count,
                new_event_count=new_count,
                baseline_config_identity=observation.baseline_config_identity,
                catalog_revision=self.catalog_revision,
                price_revision=self.price_revision,
                checked_at=now,
                completed_at=now,
                decision_reason=reason or "no_trigger",
                observation=observation,
            )
            self.cycles.upsert(tenant_id, cycle)
            return cycle

        running = OptimizationCycle(
            tenant_id=tenant_id,
            id=current_cycle_id,
            policy_id=policy.id,
            policy_revision=policy_revision,
            call_site_id=call_site_id,
            state=OptimizationCycleState.RUNNING,
            trigger=trigger,
            observed_event_count=observation.event_count,
            new_event_count=new_count,
            baseline_config_identity=observation.baseline_config_identity,
            catalog_revision=self.catalog_revision,
            price_revision=self.price_revision,
            checked_at=now,
            decision_reason="experiment_running",
            observation=observation,
        )
        self.cycles.upsert(tenant_id, running)

        if self.run_automatic is None:
            failed = running.model_copy(
                update={
                    "state": OptimizationCycleState.FAILED,
                    "completed_at": now,
                    "decision_reason": "automatic_eval_runner_not_configured",
                }
            )
            self.cycles.upsert(tenant_id, failed)
            return failed

        try:
            recommendation = self.run_automatic(policy)
        except Exception as exc:
            failed = running.model_copy(
                update={
                    "state": OptimizationCycleState.FAILED,
                    "completed_at": self.clock(),
                    "decision_reason": f"{type(exc).__name__}: {exc}",
                }
            )
            self.cycles.upsert(tenant_id, failed)
            return failed

        # The SECOND gate. It runs here, after prod replay has produced a candidate,
        # because it needs to know WHICH config to test — the customer's suite is asked
        # about a specific candidate, not about the call site in general.
        #
        # It runs on our own sandbox now rather than in the customer's CI, so unlike the
        # dispatch this replaced, its verdict is available before the cycle closes.
        gate = self._customer_eval_gate(policy, recommendation, cycle_id=current_cycle_id)

        completed = running.model_copy(
            update={
                "state": OptimizationCycleState.COMPLETED,
                "completed_at": self.clock(),
                "candidate_model": (
                    recommendation.candidate_model if recommendation is not None else None
                ),
                # Withheld when the customer's suite did not affirmatively clear the
                # candidate. A cheaper model that prod replay liked and their own tests
                # did not is not a model to recommend, and neither is one whose suite we
                # could not run at all.
                "recommended_model": (
                    None
                    if gate is not None and gate.blocks_recommendation
                    else (recommendation.recommended_model if recommendation is not None else None)
                ),
                "decision_reason": _decision_reason(recommendation, gate),
                "eval_gate": gate,
                "experiment_cost_usd": (
                    recommendation.experiment_cost_usd if recommendation is not None else None
                ),
                "recommendation": recommendation,
            }
        )
        self.cycles.upsert(tenant_id, completed)
        return completed


def _performance_regressed(
    previous: OptimizationObservation | None,
    current: OptimizationObservation,
    *,
    factor: Decimal,
) -> bool:
    """Detect material incumbent cost/call or p95 deterioration on comparable evidence."""
    if previous is None:
        return False
    if (
        previous.latency_p95_ms is not None
        and current.latency_p95_ms is not None
        and Decimal(str(current.latency_p95_ms)) > Decimal(str(previous.latency_p95_ms)) * factor
    ):
        return True
    if (
        previous.total_cost_usd is not None
        and current.total_cost_usd is not None
        and previous.event_count > 0
        and current.event_count > 0
    ):
        old_per_call = previous.total_cost_usd / previous.event_count
        new_per_call = current.total_cost_usd / current.event_count
        return new_per_call > old_per_call * factor
    return False


def _policy_revision(policy: OptimizationControlPolicy) -> str:
    """Hash semantic policy settings; operational timestamps are not configuration."""
    material = json.dumps(
        policy.model_dump(mode="json", exclude={"updated_at"}),
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(material.encode()).hexdigest()


__all__ = ["OptimizationService"]


def _decision_reason(
    recommendation: EvalRecommendation | None, gate: EvalGateOutcome | None
) -> str:
    """Why this cycle ended as it did, naming the gate that decided it.

    The eval gate's word comes first when it blocked, because "your own suite did not
    clear this" is the more useful thing to read than the prod-replay reason for a
    candidate that is not being recommended anyway.
    """
    if gate is not None and gate.blocks_recommendation:
        return f"customer_eval_gate: {gate.reason}"
    if recommendation is None:
        return "no_eligible_candidate"
    return recommendation.decision_reason
