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
        return self


__all__ = [
    "CostEstimate",
    "CostGatePhase",
    "EvalCase",
    "EvalDataset",
    "EvalRecommendation",
    "ModelCandidate",
    "ProviderKeyRef",
]
