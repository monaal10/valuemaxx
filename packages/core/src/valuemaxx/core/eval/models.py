"""Eval models — BYO-key safety + no auto-switch + honest grade cap (§8).

Hard safety rules encoded as types:
  * :class:`ProviderKeyRef` carries only a ``secret_ref`` (env var name / ARN) —
    NO plaintext field (no ``key``/``api_key``/``secret_value``). Keys are never
    persisted, never logged, never returned by a read API (§8.5, C3).
  * :class:`EvalRecommendation.auto_switch` is ``Literal[False]`` — auto-switching
    is unrepresentable; a recommendation is evidence for a human decision (§8.6).
  * ``grade_cap_invariant``: a ``RELIABLE`` grade is constructible only off an
    ``outcome_label`` or ``human_labeled`` rung; judge/reference are capped at
    ``directional`` (§8.2).
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator
from valuemaxx.core.base import StrictModel, TenantScopedModel
from valuemaxx.core.enums import EvalGrade, LabelSource

_RELIABLE_LABEL_SOURCES = frozenset({LabelSource.OUTCOME_LABEL, LabelSource.HUMAN_LABELED})


class ProviderKeyRef(StrictModel):
    """A reference to a provider key — by env var name / ARN, never plaintext (§8.5)."""

    provider: str
    secret_ref: str


class CostGatePhase(StrEnum):
    """The two cost-gate phases (§8.5 M2): smoke first, confirmation second."""

    SMOKE = "smoke"
    CONFIRMATION = "confirmation"


class EvalCandidateDisposition(StrEnum):
    """Typed outcome for every model considered by an automatic experiment."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


class CostEstimate(StrictModel):
    """An exact per-candidate cost estimate for a gate phase (the estimate IS consent)."""

    phase: CostGatePhase
    provider: str
    model: str
    estimated_usd: Decimal
    n_cases: int


class EvalCase(StrictModel):
    """One eval case drawn from real traces (§8.3)."""

    id: str
    inputs: Mapping[str, object]
    label_source: LabelSource
    source_trace_id: str | None


class EvalDataset(TenantScopedModel):
    """A versioned, stratified eval dataset built from real traces (§8.3)."""

    id: str
    name: str
    version: int
    cases: tuple[EvalCase, ...]


class ModelCandidate(StrictModel):
    """A candidate model in the search, costed fully-loaded (§8.4)."""

    provider: str
    model: str
    key_ref: ProviderKeyRef


class EvalCandidateTrial(StrictModel):
    """Complete dashboard row for one tested or skipped automatic candidate."""

    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    disposition: EvalCandidateDisposition
    skip_reason: str | None = None
    case_count: int = Field(default=0, ge=0)
    grade: EvalGrade | None = None
    parity: Decimal | None = Field(default=None, ge=Decimal(0), le=Decimal(1))
    parity_ci95: tuple[Decimal, Decimal] | None = None
    candidate_repriced_usd: Decimal | None = Field(default=None, ge=Decimal(0))
    estimated_savings_usd: Decimal | None = None
    latency_p50_ms: float | None = Field(default=None, ge=0)
    latency_p95_ms: float | None = Field(default=None, ge=0)
    latency_p99_ms: float | None = Field(default=None, ge=0)
    latency_constraint_met: bool | None = None
    experiment_cost_usd: Decimal | None = Field(default=None, ge=Decimal(0))
    experiment_cost_complete: bool = False
    decision_reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def _disposition_matches_evidence(self) -> EvalCandidateTrial:
        if self.disposition is EvalCandidateDisposition.SKIPPED:
            if not self.skip_reason:
                raise ValueError("a skipped candidate requires a skip reason")
            if self.case_count != 0:
                raise ValueError("a skipped candidate cannot report evaluated cases")
        elif self.skip_reason is not None:
            raise ValueError("a tested candidate cannot carry a skip reason")
        if self.estimated_savings_usd is not None and self.candidate_repriced_usd is None:
            raise ValueError("candidate savings requires repriced candidate cost")
        return self


class EvalRecommendation(TenantScopedModel):
    """The recommendation artifact — confidence-labeled, never auto-applied (§8.6)."""

    recommended_model: str | None
    incumbent_model: str
    # The candidate that was actually evaluated remains visible even when it did
    # not earn a recommendation. Optional only for backward-reading pre-0.4.2 rows.
    candidate_model: str | None = None
    grade: EvalGrade
    label_source: LabelSource
    parity_ci95: tuple[Decimal, Decimal]
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    latency_p99_ms: float | None
    sample_disagreements: tuple[Mapping[str, object], ...]
    gap_distribution: Mapping[str, int]
    pareto_frontier: tuple[Mapping[str, object], ...]
    methodology: str
    auto_switch: Literal[False] = False
    # Existing latency fields describe the candidate. The incumbent fields make the
    # comparison explicit; null means that side was not measured on this workload.
    incumbent_latency_p50_ms: float | None = None
    incumbent_latency_p95_ms: float | None = None
    incumbent_latency_p99_ms: float | None = None
    # A user constraint of 1.05 means candidate p95 may be at most 5% slower. None
    # means no latency gate was requested. ``latency_constraint_met=None`` means the
    # gate could not be evaluated (or was not requested), never an implicit pass.
    max_latency_factor: Decimal | None = Field(default=None, gt=Decimal(0))
    latency_constraint_met: bool | None = None
    # Estimated list-price cost of the paid candidate replay calls in this experiment.
    # The breakdown preserves every model tested by automatic search. ``complete`` is
    # false if provider usage or a price card was missing for any paid replay call.
    experiment_cost_usd: Decimal | None = Field(default=None, ge=Decimal(0))
    experiment_cost_breakdown: Mapping[str, Decimal] = Field(default_factory=dict)
    experiment_cost_complete: bool = False
    experiment_cost_note: str = "candidate replay cost not measured"
    # Typed decision evidence for dashboards/coordinators. Older rows read with
    # conservative defaults; new reports always populate these fields so consumers
    # never have to parse the human-readable methodology string.
    case_count: int = Field(default=0, ge=0)
    parity: Decimal = Field(default=Decimal(0), ge=Decimal(0), le=Decimal(1))
    incumbent_observed_usd: Decimal | None = Field(default=None, ge=Decimal(0))
    candidate_repriced_usd: Decimal | None = Field(default=None, ge=Decimal(0))
    estimated_savings_usd: Decimal | None = None
    decision_reason: str = "unknown"
    candidate_trials: tuple[EvalCandidateTrial, ...] = ()

    @model_validator(mode="after")
    def _grade_cap_invariant(self) -> EvalRecommendation:
        """RELIABLE only off an outcome_label / human_labeled rung (§8.2)."""
        if self.grade is EvalGrade.RELIABLE and self.label_source not in _RELIABLE_LABEL_SOURCES:
            raise ValueError(
                "a RELIABLE grade requires label_source in "
                "{outcome_label, human_labeled}; judge/reference cap at directional (§8.2)"
            )
        candidate_latency = (self.latency_p50_ms, self.latency_p95_ms, self.latency_p99_ms)
        incumbent_latency = (
            self.incumbent_latency_p50_ms,
            self.incumbent_latency_p95_ms,
            self.incumbent_latency_p99_ms,
        )
        for name, values in (
            ("candidate", candidate_latency),
            ("incumbent", incumbent_latency),
        ):
            if any(value is None for value in values) and any(
                value is not None for value in values
            ):
                raise ValueError(f"{name} latency percentiles must be all measured or all unknown")
        if self.latency_constraint_met is not None:
            if (
                self.max_latency_factor is None
                or self.latency_p95_ms is None
                or self.incumbent_latency_p95_ms is None
            ):
                raise ValueError(
                    "a latency constraint verdict requires the factor and both p95 measurements"
                )
            expected = Decimal(str(self.latency_p95_ms)) <= (
                Decimal(str(self.incumbent_latency_p95_ms)) * self.max_latency_factor
            )
            if self.latency_constraint_met is not expected:
                raise ValueError(
                    "latency constraint verdict must match the measured p95 comparison"
                )
        elif (
            self.max_latency_factor is not None
            and self.latency_p95_ms is not None
            and self.incumbent_latency_p95_ms is not None
        ):
            raise ValueError("measured p95 values require a latency constraint verdict")
        if self.experiment_cost_complete and self.experiment_cost_usd is None:
            raise ValueError("a complete experiment cost requires a priced total")
        if self.experiment_cost_usd is None and self.experiment_cost_breakdown:
            raise ValueError("an experiment cost breakdown requires a priced total")
        if self.estimated_savings_usd is not None:
            if self.incumbent_observed_usd is None or self.candidate_repriced_usd is None:
                raise ValueError("estimated savings requires both observed and repriced cost")
            if self.estimated_savings_usd != (
                self.incumbent_observed_usd - self.candidate_repriced_usd
            ):
                raise ValueError("estimated savings must match observed minus repriced cost")
        return self


__all__ = [
    "CostEstimate",
    "CostGatePhase",
    "EvalCandidateDisposition",
    "EvalCandidateTrial",
    "EvalCase",
    "EvalDataset",
    "EvalRecommendation",
    "ModelCandidate",
    "ProviderKeyRef",
]
