"""REPORT — the diffable recommendation artifact (JSON source of truth + markdown) (§8.6).

The recommendation is **evidence for a human decision, never an auto-switch**. It
is a core :class:`~valuemaxx.core.EvalRecommendation` (the JSON source of truth)
carrying: parity with a **95% CI** (the significance layer Promptfoo/Braintrust
omit), observed-traffic repricing, measured latency when available, the
**sample disagreements** (where the cheaper model differed — the trust-builder), the
gap distribution across cohorts, the Pareto frontier with dominated points flagged,
the full methodology (label source + human-label count), and the confidence grade
(``reliable``/``directional``, honestly capped by the label source).

:func:`render_markdown` derives the human/PR view **from** the JSON — the JSON is
the single source of truth, so the two never drift. ``auto_switch`` is always
``False`` (``Literal[False]`` in core — ``True`` is unrepresentable).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from valuemaxx.core import LabelSource
from valuemaxx.core.enums import LABEL_SOURCE_STRENGTH
from valuemaxx.domain import EvalRecommendation
from valuemaxx.eval.grade import grade_for_label_source
from valuemaxx.eval.stats import wilson_ci

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from valuemaxx.core import TenantId
    from valuemaxx.eval.grade import CaseGrade
    from valuemaxx.eval.search import ParetoPoint
    from valuemaxx.eval.stats import Percentiles


@dataclass(frozen=True, slots=True)
class RecommendationInputs:
    """Everything the report needs to assemble the recommendation artifact (§8.6).

    A frozen dataclass (eval-local). ``candidate_model`` is what was tested; the
    builder emits a recommendation only after both quality and cost pass.
    """

    tenant_id: TenantId
    candidate_model: str
    incumbent_model: str
    graded_cases: Sequence[CaseGrade]
    incumbent_latency: Percentiles | None
    candidate_latency: Percentiles | None
    max_latency_factor: Decimal | None
    incumbent_observed_usd: Decimal | None
    candidate_repriced_usd: Decimal | None
    pareto: Sequence[ParetoPoint]
    human_label_count: int
    minimum_parity: Decimal = Decimal("0.8")
    experiment_cost_usd: Decimal | None = None
    experiment_cost_breakdown: Mapping[str, Decimal] | None = None
    experiment_cost_complete: bool = False
    experiment_cost_note: str = "candidate replay cost not measured"


def build_recommendation(inputs: RecommendationInputs) -> EvalRecommendation:
    """Assemble the diffable recommendation artifact from the graded funnel (§8.6).

    Computes the parity proportion + its 95% Wilson CI, the per-cohort gap
    distribution, the sample disagreements, the serialized Pareto frontier (with the
    dominated flag), and the methodology (label source, human-label count, projected
    observed-cost delta). The grade and label source are derived from the evidence
    rungs the cases actually used, never from what the caller requested.
    """
    total = len(inputs.graded_cases)
    passes = sum(1 for g in inputs.graded_cases if g.passed)
    low, high = wilson_ci(successes=passes, n=total) if total else (0.0, 0.0)
    parity_ci95 = (_to_money4(low), _to_money4(high))

    label_source = _actual_label_source(inputs.graded_cases)
    grade = grade_for_label_source(label_source)
    parity = Decimal(passes) / Decimal(total) if total else Decimal(0)
    cost_known = (
        inputs.incumbent_observed_usd is not None and inputs.candidate_repriced_usd is not None
    )
    cheaper = (
        cost_known
        and inputs.incumbent_observed_usd is not None
        and inputs.candidate_repriced_usd is not None
        and inputs.candidate_repriced_usd < inputs.incumbent_observed_usd
    )
    quality_passed = total > 0 and parity >= inputs.minimum_parity
    latency_constraint_met = _latency_constraint_met(inputs)
    latency_eligible = inputs.max_latency_factor is None or latency_constraint_met is True
    recommended_model = (
        inputs.candidate_model if quality_passed and cheaper and latency_eligible else None
    )
    decision = _decision_reason(
        quality_passed=quality_passed,
        cost_known=cost_known,
        cheaper=cheaper,
        latency_constrained=inputs.max_latency_factor is not None,
        latency_constraint_met=latency_constraint_met,
    )

    return EvalRecommendation(
        tenant_id=inputs.tenant_id,
        recommended_model=recommended_model,
        incumbent_model=inputs.incumbent_model,
        candidate_model=inputs.candidate_model,
        grade=grade,
        label_source=label_source,
        parity_ci95=parity_ci95,
        latency_p50_ms=None if inputs.candidate_latency is None else inputs.candidate_latency.p50,
        latency_p95_ms=None if inputs.candidate_latency is None else inputs.candidate_latency.p95,
        latency_p99_ms=None if inputs.candidate_latency is None else inputs.candidate_latency.p99,
        incumbent_latency_p50_ms=(
            None if inputs.incumbent_latency is None else inputs.incumbent_latency.p50
        ),
        incumbent_latency_p95_ms=(
            None if inputs.incumbent_latency is None else inputs.incumbent_latency.p95
        ),
        incumbent_latency_p99_ms=(
            None if inputs.incumbent_latency is None else inputs.incumbent_latency.p99
        ),
        max_latency_factor=inputs.max_latency_factor,
        latency_constraint_met=latency_constraint_met,
        experiment_cost_usd=inputs.experiment_cost_usd,
        experiment_cost_breakdown=inputs.experiment_cost_breakdown or {},
        experiment_cost_complete=inputs.experiment_cost_complete,
        experiment_cost_note=inputs.experiment_cost_note,
        case_count=total,
        parity=parity,
        incumbent_observed_usd=inputs.incumbent_observed_usd,
        candidate_repriced_usd=inputs.candidate_repriced_usd,
        estimated_savings_usd=(
            None
            if inputs.incumbent_observed_usd is None or inputs.candidate_repriced_usd is None
            else inputs.incumbent_observed_usd - inputs.candidate_repriced_usd
        ),
        decision_reason=decision,
        sample_disagreements=_disagreements(inputs.graded_cases),
        gap_distribution=_gap_distribution(inputs.graded_cases),
        pareto_frontier=_pareto(inputs.pareto),
        methodology=_methodology(
            inputs, label_source=label_source, parity=parity, decision=decision
        ),
        auto_switch=False,
    )


def render_markdown(rec: EvalRecommendation) -> str:
    """Render the human/PR markdown view derived FROM the recommendation JSON (§8.6).

    The JSON is the source of truth; this view reads only the artifact's fields, so
    the markdown can never disagree with the JSON. When no model won, it renders a
    clear "no switch" rather than a fake recommendation.
    """
    lines: list[str] = ["# Model recommendation (evidence, not an auto-switch)", ""]
    if rec.recommended_model is None:
        lines.append(f"**No switch recommended** — no candidate beat `{rec.incumbent_model}`.")
    else:
        lines.append(
            f"**Recommended:** `{rec.recommended_model}` vs incumbent `{rec.incumbent_model}`"
        )
    low, high = rec.parity_ci95
    lines.extend(
        [
            "",
            f"- Confidence: **{rec.grade.value}** (label source: `{rec.label_source.value}`)",
            f"- Parity 95% CI: [{low}, {high}]",
            *_latency_lines(rec),
            _experiment_cost_line(rec),
            f"- Sample disagreements: {len(rec.sample_disagreements)}",
            f"- Gap by cohort: {dict(rec.gap_distribution)}",
            "",
            f"_Methodology:_ {rec.methodology}",
            "",
            f"auto_switch = {rec.auto_switch} — promotion is a human decision "
            "(human -> canary -> auto-rollback), never automatic.",
        ]
    )
    return "\n".join(lines)


def _disagreements(cases: Sequence[CaseGrade]) -> tuple[Mapping[str, object], ...]:
    """The cases where the candidate's output differed from the incumbent's."""
    return tuple(
        {
            "case_id": g.case_id,
            "cohort": g.cohort,
            "incumbent": g.incumbent_prediction,
            "candidate": g.candidate_prediction,
            "passed": g.passed,
        }
        for g in cases
        if g.candidate_prediction != g.incumbent_prediction
    )


def _gap_distribution(cases: Sequence[CaseGrade]) -> dict[str, int]:
    """Failures per cohort across the graded set (where the candidate fell short)."""
    gaps: dict[str, int] = {}
    for g in cases:
        if not g.passed:
            gaps[g.cohort] = gaps.get(g.cohort, 0) + 1
    return gaps


def _pareto(points: Sequence[ParetoPoint]) -> tuple[Mapping[str, object], ...]:
    """Serialize the Pareto frontier with each point's dominated flag."""
    return tuple(
        {
            "model": p.model,
            "quality": p.quality,
            "cost_usd": p.cost_usd,
            "latency_ms_p50": p.latency_ms_p50,
            "dominated": p.dominated,
        }
        for p in points
    )


def _methodology(
    inputs: RecommendationInputs,
    *,
    label_source: LabelSource,
    parity: Decimal,
    decision: str,
) -> str:
    """Record only evidence the run actually observed or deterministically repriced."""
    savings = (
        None
        if inputs.incumbent_observed_usd is None or inputs.candidate_repriced_usd is None
        else inputs.incumbent_observed_usd - inputs.candidate_repriced_usd
    )
    return (
        f"label_source={label_source.value}; "
        f"candidate_model={inputs.candidate_model}; "
        f"human_labels={inputs.human_label_count}; "
        f"n_cases={len(inputs.graded_cases)}; "
        f"parity={parity:.3f}; "
        f"minimum_parity={inputs.minimum_parity}; "
        f"incumbent_observed_usd={inputs.incumbent_observed_usd}; "
        f"candidate_repriced_usd={inputs.candidate_repriced_usd}; "
        f"estimated_savings_usd={savings}; "
        f"incumbent_latency_p95_ms="
        f"{None if inputs.incumbent_latency is None else inputs.incumbent_latency.p95}; "
        f"candidate_latency_p95_ms="
        f"{None if inputs.candidate_latency is None else inputs.candidate_latency.p95}; "
        f"max_latency_factor={inputs.max_latency_factor}; "
        f"experiment_cost_usd={inputs.experiment_cost_usd}; "
        f"experiment_cost_complete={inputs.experiment_cost_complete}; "
        f"decision={decision}"
    )


def _actual_label_source(cases: Sequence[CaseGrade]) -> LabelSource:
    """Return the least-strong evidence rung actually used across the cases.

    The ranking lives on the enum in core, not here: a second copy is a place for the
    two to disagree, and a rung added without a rank must fail loudly rather than be
    quietly treated as the strongest.
    """
    return min(
        (case.label_source for case in cases),
        key=LABEL_SOURCE_STRENGTH.__getitem__,
        default=LabelSource.REFERENCE,
    )


def _decision_reason(
    *,
    quality_passed: bool,
    cost_known: bool,
    cheaper: bool,
    latency_constrained: bool,
    latency_constraint_met: bool | None,
) -> str:
    if not quality_passed:
        return "quality_below_floor"
    if not cost_known:
        return "cost_unknown"
    if not cheaper:
        return "not_cheaper"
    if latency_constrained and latency_constraint_met is None:
        return "latency_unknown"
    if latency_constrained and latency_constraint_met is False:
        return "latency_above_limit"
    return "recommend"


def _latency_constraint_met(inputs: RecommendationInputs) -> bool | None:
    """Evaluate the user's p95 slowdown budget only from measured percentiles."""
    if inputs.max_latency_factor is None:
        return None
    if inputs.incumbent_latency is None or inputs.candidate_latency is None:
        return None
    limit = Decimal(str(inputs.incumbent_latency.p95)) * inputs.max_latency_factor
    return Decimal(str(inputs.candidate_latency.p95)) <= limit


def _latency_lines(rec: EvalRecommendation) -> tuple[str, ...]:
    """Render both sides and the gate; unknown measurements remain explicit."""
    candidate = (
        "- Candidate latency: not measured"
        if rec.latency_p50_ms is None
        else (
            f"- Candidate latency: p50 {rec.latency_p50_ms}ms / "
            f"p95 {rec.latency_p95_ms}ms / p99 {rec.latency_p99_ms}ms"
        )
    )
    incumbent = (
        "- Incumbent latency: not measured"
        if rec.incumbent_latency_p50_ms is None
        else (
            f"- Incumbent latency: p50 {rec.incumbent_latency_p50_ms}ms / "
            f"p95 {rec.incumbent_latency_p95_ms}ms / "
            f"p99 {rec.incumbent_latency_p99_ms}ms"
        )
    )
    if rec.max_latency_factor is None:
        constraint = "- Latency constraint: none requested"
    elif rec.latency_constraint_met is None:
        constraint = f"- Latency constraint: {rec.max_latency_factor}x p95; not measurable"
    else:
        verdict = "passed" if rec.latency_constraint_met else "failed"
        constraint = f"- Latency constraint: {rec.max_latency_factor}x p95; {verdict}"
    return (candidate, incumbent, constraint)


def _experiment_cost_line(rec: EvalRecommendation) -> str:
    """Render aggregate paid replay spend and whether every call was priceable."""
    if rec.experiment_cost_usd is None:
        return f"- Experiment replay cost: not measured ({rec.experiment_cost_note})"
    coverage = "complete" if rec.experiment_cost_complete else "partial"
    return (
        f"- Experiment replay cost: ${rec.experiment_cost_usd} ({coverage}); "
        f"by model {dict(rec.experiment_cost_breakdown)}; {rec.experiment_cost_note}"
    )


def _to_money4(value: float) -> Decimal:
    """Quantize a proportion to 4 decimal places as a Decimal (the CI bounds)."""
    return Decimal(str(value)).quantize(Decimal("0.0001"))


__all__ = ["RecommendationInputs", "build_recommendation", "render_markdown"]
