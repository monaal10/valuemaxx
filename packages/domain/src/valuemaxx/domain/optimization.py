"""Typed contracts for continuous configuration optimization.

The optimizer changes only provider request configuration. Structural linter findings
remain separate artifacts, and every candidate states the evidence tier it has earned.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from enum import IntEnum, StrEnum
from typing import Final

from pydantic import Field, computed_field, model_validator
from valuemaxx.core.base import StrictModel, TenantScopedModel
from valuemaxx.domain.eval.customer_eval import EvalGateOutcome
from valuemaxx.domain.eval.models import EvalRecommendation, ProviderKeyRef

_Hash = str
RAMP_STAGES: Final[tuple[int, ...]] = (1, 5, 25, 100)
"""The fixed progressive rollout, smallest first. Percentages are not configurable;
how long each one dwells is."""

_RAMP = RAMP_STAGES


class EvidenceTier(IntEnum):
    """Evidence ladder; a tier may be earned only after all lower tiers."""

    STATIC = 1
    REPLAY = 2
    LIVE_GUARDRAILS = 3
    OUTCOME_NON_INFERIORITY = 4


class LinterFindingKind(StrEnum):
    """Structural facts the linter can report without interpreting semantics."""

    CACHE_MISALIGNMENT = "cache_misalignment"
    DUPLICATE_CALL = "duplicate_call"
    REPEATED_TOOL_BLOCK = "repeated_tool_block"
    UNUSED_RETRIEVAL = "unused_retrieval"
    WEAK_CONFIG_IDENTITY = "weak_config_identity"


class BaselineStatus(StrEnum):
    """Lifecycle state of a derived call-site baseline."""

    BURN_IN = "burn_in"
    ACTIVE = "active"
    SUPERSEDED = "superseded"


class BaselineCause(StrEnum):
    """Why a newly dominant baseline appeared."""

    CUSTOMER_CHANGE = "customer_change"
    APPLIED_CANDIDATE = "applied_candidate"


class MeasurementSubstrate(StrEnum):
    """What a baseline measurement was measured ON.

    Part of a measurement's identity, not a label on it: replaying production traffic
    and running the customer's own suite answer different questions, so one substrate's
    measured incumbent is never a valid control for the other's gate.
    """

    PROD_REPLAY = "prod_replay"
    CUSTOMER_EVAL = "customer_eval"


class MeasurementStaleReason(StrEnum):
    """Why a cached incumbent measurement may not be reused.

    ``alias_ttl_expired`` exists because one input is not hashable: a provider silently
    changing what a floating model alias points at. `gpt-5-mini` in November is not
    `gpt-5-mini` in January and nothing observable says so, which makes a TTL the only
    available defence rather than caution for its own sake. A dated snapshot is covered
    by the fingerprint and needs no expiry at all.
    """

    FINGERPRINT_CHANGED = "fingerprint_changed"
    ALIAS_TTL_EXPIRED = "alias_ttl_expired"


class CandidateStatus(StrEnum):
    """Current disposition of a candidate configuration."""

    PREFILTERED = "prefiltered"
    EVALUATING = "evaluating"
    PASSED = "passed"
    FAILED = "failed"
    INVALIDATED = "invalidated"


class ApplicationMode(StrEnum):
    """Who authorizes a candidate after it earns sufficient evidence."""

    APPROVE = "approve"
    AUTO = "auto"


class ExperimentState(StrEnum):
    """Lifecycle of one exclusive experiment at a call site."""

    PENDING = "pending"
    RUNNING = "running"
    HELD = "held"
    COMPLETED = "completed"
    ROLLED_BACK = "rolled_back"
    INVALIDATED = "invalidated"


class OptimizationCycleState(StrEnum):
    """Durable state of one continuous-control check or experiment run."""

    NO_ACTION = "no_action"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class OptimizationTrigger(StrEnum):
    """Evidence change that justified spending money on a new experiment."""

    MANUAL = "manual"
    INITIAL_EVIDENCE = "initial_evidence"
    NEW_EVIDENCE = "new_evidence"
    BASELINE_CHANGED = "baseline_changed"
    CATALOG_CHANGED = "catalog_changed"
    PRICE_CHANGED = "price_changed"
    PERFORMANCE_REGRESSION = "performance_regression"
    POLICY_CHANGED = "policy_changed"


class RollbackSignal(StrEnum):
    """Fast signals allowed to trigger rollback; delayed outcomes are excluded."""

    ERROR_RATE = "error_rate"
    REFUSAL_RATE = "refusal_rate"
    PARSE_FAILURE_RATE = "parse_failure_rate"
    P95_LATENCY = "p95_latency"


class ConfigIdentity(StrictModel):
    """Gateway-computed identity with independently attributable hashes."""

    system_hash: _Hash = Field(pattern=r"^[0-9a-f]{64}$")
    tools_hash: _Hash = Field(pattern=r"^[0-9a-f]{64}$")
    params_hash: _Hash = Field(pattern=r"^[0-9a-f]{64}$")
    template_strength: Decimal = Field(ge=Decimal(0), le=Decimal(1))

    @computed_field
    @property
    def combined(self) -> str:
        """Stable identity for grouping while preserving component attribution."""
        material = json.dumps(
            {
                "systemHash": self.system_hash,
                "toolsHash": self.tools_hash,
                "paramsHash": self.params_hash,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(material.encode()).hexdigest()

    @computed_field
    @property
    def weak(self) -> bool:
        """Whether dynamic content overwhelmed the inferred system template."""
        return self.template_strength < Decimal("0.3")


class OptimizationConfig(StrictModel):
    """One request-body configuration in the discrete search space."""

    model: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    reasoning_effort: str | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    cache_breakpoint: int | None = Field(default=None, ge=0)
    history_depth: int | None = Field(default=None, ge=0)


class OptimizationConstraints(StrictModel):
    """Customer-stated quality and latency bounds; cost remains the objective."""

    outcome_margin: Decimal = Field(ge=Decimal(0), le=Decimal(1))
    max_latency_factor: Decimal = Field(gt=Decimal(0))
    error_rate_may_increase: bool = False
    refusal_rate_may_increase: bool = False


class CandidateMetrics(StrictModel):
    """Observed metrics for a candidate at one evidence tier."""

    cost_per_unit: Decimal = Field(ge=Decimal(0))
    outcome_rate: Decimal | None = Field(default=None, ge=Decimal(0), le=Decimal(1))
    error_rate: Decimal = Field(ge=Decimal(0), le=Decimal(1))
    refusal_rate: Decimal = Field(ge=Decimal(0), le=Decimal(1))
    p95_latency_ms: int = Field(ge=0)
    sample_size: int = Field(ge=0)


class FrontierEntry(StrictModel):
    """One honest row of the cost/quality evidence frontier."""

    config: OptimizationConfig
    metrics: CandidateMetrics
    evidence_tier: EvidenceTier
    status: CandidateStatus
    failed_constraints: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _passed_means_no_failed_constraint(self) -> FrontierEntry:
        if self.status is CandidateStatus.PASSED and self.failed_constraints:
            raise ValueError("a passed candidate cannot carry failed constraints")
        return self


class CallSiteBaseline(TenantScopedModel):
    """A derived, retained baseline for one discovered call site."""

    id: str = Field(min_length=1)
    call_site_id: str = Field(min_length=1)
    config_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: BaselineStatus
    dominant_share: Decimal = Field(ge=Decimal(0), le=Decimal(1))
    outcome_rate: Decimal | None = Field(default=None, ge=Decimal(0), le=Decimal(1))
    cause: BaselineCause
    activated_at: datetime

    @model_validator(mode="after")
    def _burn_in_has_no_rate(self) -> CallSiteBaseline:
        if self.status is BaselineStatus.BURN_IN and self.outcome_rate is not None:
            raise ValueError("a burn-in baseline cannot anchor an outcome-rate test")
        return self


class LinterFinding(TenantScopedModel):
    """A structural finding for human action, separate from applyable configs."""

    id: str = Field(min_length=1)
    call_site_id: str = Field(min_length=1)
    kind: LinterFindingKind
    summary: str = Field(min_length=1)
    evidence: str = Field(min_length=1)
    evidence_tier: EvidenceTier
    estimated_savings_usd: Decimal | None = Field(default=None, ge=Decimal(0))

    @model_validator(mode="after")
    def _findings_are_static(self) -> LinterFinding:
        if self.evidence_tier is not EvidenceTier.STATIC:
            raise ValueError("structural linter findings earn only the static tier")
        return self


class ApplicationPolicy(TenantScopedModel):
    """Explicit per-call-site opt-in and the mandatory progressive ramp."""

    call_site_id: str = Field(min_length=1)
    mode: ApplicationMode
    enabled: bool = False
    ramp_percentages: tuple[int, ...] = _RAMP
    ramp_stage_min_minutes: int = Field(default=60, ge=0)
    ramp_stage_min_requests: int = Field(default=100, ge=0)

    @model_validator(mode="after")
    def _fixed_safe_ramp(self) -> ApplicationPolicy:
        if self.ramp_percentages != _RAMP:
            raise ValueError("application ramp must be exactly 1% -> 5% -> 25% -> 100%")
        return self


class OptimizationControlPolicy(TenantScopedModel):
    """Persistent rule for when and how one stable call site may be optimized.

    Provider credentials remain references to server-side secrets. The policy never
    stores key material, and it describes one call site rather than a per-request
    routing policy.
    """

    id: str = Field(min_length=1)
    call_site_id: str = Field(min_length=1)
    incumbent_model: str = Field(min_length=1)
    enabled: bool
    mode: ApplicationMode
    provider_key_refs: tuple[ProviderKeyRef, ...]
    minimum_new_calls: int = Field(gt=0)
    cooldown_hours: int = Field(ge=0)
    max_latency_factor: Decimal = Field(gt=Decimal(0))
    max_candidates: int = Field(gt=0, le=10)
    performance_regression_factor: Decimal = Field(default=Decimal("1.20"), gt=Decimal(1))
    criterion: str = ""
    #: Whether the customer's own eval suite is a SECOND gate alongside prod replay.
    #:
    #: A boolean, deliberately, not a three-way substrate choice. Replaying the
    #: customer's real traffic is not optional: a system that has never looked at their
    #: production workload has no business recommending a change to it. Turning this on
    #: adds a gate a candidate must also clear; it can never take one away.
    customer_evals_enabled: bool = False
    updated_at: datetime

    @property
    def provider_secret_refs(self) -> dict[str, str]:
        """Return the ephemeral runner mapping without exposing secret values."""
        return {ref.provider: ref.secret_ref for ref in self.provider_key_refs}

    @model_validator(mode="after")
    def _provider_refs_are_unique(self) -> OptimizationControlPolicy:
        providers = [ref.provider for ref in self.provider_key_refs]
        if len(providers) != len(set(providers)):
            raise ValueError("each provider key ref must be unique")
        if self.enabled and not self.provider_key_refs:
            raise ValueError("an enabled optimization policy requires a provider key ref")
        return self


class OptimizationObservation(StrictModel):
    """Aggregate evidence observed for one incumbent call-site configuration."""

    event_count: int = Field(ge=0)
    priced_event_count: int = Field(ge=0)
    total_cost_usd: Decimal | None = Field(default=None, ge=Decimal(0))
    cost_complete: bool
    latency_sample_count: int = Field(ge=0)
    latency_p50_ms: float | None = Field(default=None, ge=0)
    latency_p95_ms: float | None = Field(default=None, ge=0)
    latency_p99_ms: float | None = Field(default=None, ge=0)
    cache_read_tokens: int = Field(ge=0)
    total_input_tokens: int = Field(ge=0)
    baseline_config_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    observed_at: datetime

    @model_validator(mode="after")
    def _observation_is_internally_complete(self) -> OptimizationObservation:
        if self.priced_event_count > self.event_count:
            raise ValueError("priced event count cannot exceed event count")
        if self.cost_complete != (
            self.event_count > 0 and self.priced_event_count == self.event_count
        ):
            raise ValueError("cost completeness must match priced event coverage")
        latencies = (self.latency_p50_ms, self.latency_p95_ms, self.latency_p99_ms)
        if any(value is None for value in latencies) != all(value is None for value in latencies):
            raise ValueError("latency percentiles must be all measured or all unknown")
        if (self.latency_sample_count == 0) != all(value is None for value in latencies):
            raise ValueError("latency sample count must match percentile availability")
        if self.cache_read_tokens > self.total_input_tokens:
            raise ValueError("cache reads cannot exceed total input")
        return self


class OptimizationCycle(TenantScopedModel):
    """Retained result of one continuous optimization decision and optional run."""

    id: str = Field(min_length=1)
    policy_id: str = Field(min_length=1)
    policy_revision: str = Field(default="unknown", min_length=1)
    call_site_id: str = Field(min_length=1)
    state: OptimizationCycleState
    trigger: OptimizationTrigger | None = None
    observed_event_count: int = Field(ge=0)
    new_event_count: int = Field(ge=0)
    baseline_config_identity: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    catalog_revision: str = Field(min_length=1)
    price_revision: str = Field(default="unknown", min_length=1)
    checked_at: datetime
    completed_at: datetime | None = None
    candidate_model: str | None = None
    recommended_model: str | None = None
    decision_reason: str = Field(min_length=1)
    experiment_cost_usd: Decimal | None = Field(default=None, ge=Decimal(0))
    observation: OptimizationObservation | None = None
    recommendation: EvalRecommendation | None = None
    #: What the customer's own suite said about this cycle's candidate, when that
    #: second gate is enabled. ``None`` means it was never consulted — a different
    #: fact from "it was consulted and said nothing", which is an outcome with
    #: ``evaluated=False``.
    eval_gate: EvalGateOutcome | None = None

    @model_validator(mode="after")
    def _state_matches_completion(self) -> OptimizationCycle:
        terminal = self.state in {
            OptimizationCycleState.NO_ACTION,
            OptimizationCycleState.COMPLETED,
            OptimizationCycleState.FAILED,
        }
        if terminal != (self.completed_at is not None):
            raise ValueError("completed_at must be present exactly for terminal cycle states")
        if self.state is OptimizationCycleState.RUNNING and self.trigger is None:
            raise ValueError("a running optimization cycle requires a trigger")
        if self.new_event_count > self.observed_event_count:
            raise ValueError("new event count cannot exceed observed event count")
        if (
            self.observation is not None
            and self.observation.event_count != self.observed_event_count
        ):
            raise ValueError("cycle event count must match its observation")
        if self.recommendation is not None:
            if self.recommendation.tenant_id != self.tenant_id:
                raise ValueError("cycle and recommendation tenant must match")
            if self.recommendation.candidate_model != self.candidate_model:
                raise ValueError("cycle candidate must match its recommendation")
            if self.recommendation.recommended_model != self.recommended_model:
                raise ValueError("cycle winner must match its recommendation")
        return self


class OptimizationExperiment(TenantScopedModel):
    """One candidate change tested exclusively against one retained baseline."""

    id: str = Field(min_length=1)
    call_site_id: str = Field(min_length=1)
    baseline_id: str = Field(min_length=1)
    candidate: OptimizationConfig
    state: ExperimentState
    ramp_percentage: int
    started_at: datetime
    invalidation_reason: str | None = None
    rollback_signal: RollbackSignal | None = None

    @model_validator(mode="after")
    def _valid_ramp_and_terminal_reason(self) -> OptimizationExperiment:
        if self.ramp_percentage not in _RAMP:
            raise ValueError("experiment ramp must be one of 1%, 5%, 25%, or 100%")
        if self.state is ExperimentState.INVALIDATED and not self.invalidation_reason:
            raise ValueError("an invalidated experiment must retain its reason")
        if self.state is ExperimentState.ROLLED_BACK and self.rollback_signal is None:
            raise ValueError("a rolled-back experiment must name its fast signal")
        return self


class OptimizationDeployment(TenantScopedModel):
    """A separately authorized production deployment; recommendations stay evidence."""

    id: str = Field(min_length=1)
    policy: ApplicationPolicy
    source_config_identity: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_config: OptimizationConfig
    authorized_by: str = Field(min_length=1)
    authorized_at: datetime
    ramp_percentage: int = 1
    ramp_entered_at: datetime | None = None
    ramp_entered_event_count: int = Field(default=0, ge=0)
    kill_switch_active: bool = False
    stopped_by: str | None = None
    stopped_at: datetime | None = None
    stop_reason: str | None = None

    @model_validator(mode="after")
    def _requires_explicit_matching_opt_in(self) -> OptimizationDeployment:
        if not self.policy.enabled:
            raise ValueError("deployment requires explicit per-call-site opt-in")
        if self.policy.tenant_id != self.tenant_id:
            raise ValueError("deployment and policy tenant must match")
        if self.ramp_percentage not in _RAMP:
            raise ValueError("deployment ramp must be one of 1%, 5%, 25%, or 100%")
        if self.kill_switch_active and (self.stopped_by is None or self.stopped_at is None):
            raise ValueError("a stopped deployment must name who stopped it and when")
        return self


__all__ = [
    "RAMP_STAGES",
    "ApplicationMode",
    "ApplicationPolicy",
    "BaselineCause",
    "BaselineStatus",
    "CallSiteBaseline",
    "CandidateMetrics",
    "CandidateStatus",
    "ConfigIdentity",
    "EvidenceTier",
    "ExperimentState",
    "FrontierEntry",
    "LinterFinding",
    "LinterFindingKind",
    "OptimizationConfig",
    "OptimizationConstraints",
    "OptimizationControlPolicy",
    "OptimizationCycle",
    "OptimizationCycleState",
    "OptimizationDeployment",
    "OptimizationExperiment",
    "OptimizationObservation",
    "OptimizationTrigger",
    "RollbackSignal",
]
