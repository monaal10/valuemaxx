"""REPORT: the diffable recommendation artifact — JSON source of truth, never auto-switch (§8.6)."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from uuid import UUID

from valuemaxx.core import EvalGrade, LabelSource, TenantId
from valuemaxx.domain import EvalRecommendation
from valuemaxx.eval.grade import CaseGrade
from valuemaxx.eval.report import (
    RecommendationInputs,
    build_recommendation,
    render_markdown,
)
from valuemaxx.eval.search import ParetoPoint
from valuemaxx.eval.stats import Percentiles

_TENANT = TenantId(UUID("22222222-2222-2222-2222-222222222222"))
_INCUMBENT_LATENCY = Percentiles(p50=100.0, p95=200.0, p99=300.0)
_CANDIDATE_LATENCY = Percentiles(p50=80.0, p95=180.0, p99=260.0)


def _grade(
    cid: str,
    *,
    passed: bool,
    cohort: str = "default",
    label_source: LabelSource = LabelSource.OUTCOME_LABEL,
    inc: str = "ref",
    cand: str = "ref",
) -> CaseGrade:
    reliable = label_source is LabelSource.OUTCOME_LABEL
    return CaseGrade(
        case_id=cid,
        candidate_model="cheap-1",
        passed=passed,
        label_source=label_source,
        grade=EvalGrade.RELIABLE if reliable else EvalGrade.DIRECTIONAL,
        incumbent_prediction=inc,
        candidate_prediction=cand,
        cohort=cohort,
    )


def _inputs(
    *,
    candidate: str = "cheap-1",
    grades: list[CaseGrade] | None = None,
    incumbent_usd: Decimal | None = Decimal("1000.00"),
    candidate_usd: Decimal | None = Decimal("250.00"),
    incumbent_latency: Percentiles | None = _INCUMBENT_LATENCY,
    candidate_latency: Percentiles | None = _CANDIDATE_LATENCY,
    max_latency_factor: Decimal | None = None,
) -> RecommendationInputs:
    if grades is None:
        grades = [_grade(f"c{i}", passed=True) for i in range(18)] + [
            _grade(f"c{i}", passed=False) for i in range(18, 20)
        ]
    return RecommendationInputs(
        tenant_id=_TENANT,
        candidate_model=candidate,
        incumbent_model="big-1",
        graded_cases=grades,
        incumbent_latency=incumbent_latency,
        candidate_latency=candidate_latency,
        max_latency_factor=max_latency_factor,
        incumbent_observed_usd=incumbent_usd,
        candidate_repriced_usd=candidate_usd,
        pareto=(
            ParetoPoint(
                model="cheap-1", quality=0.9, cost_usd=2.0, latency_ms_p50=80.0, dominated=False
            ),
            ParetoPoint(
                model="dom", quality=0.5, cost_usd=9.0, latency_ms_p50=300.0, dominated=True
            ),
        ),
        human_label_count=60,
    )


# ---------------------------------------------------------------- build_recommendation


def test_build_returns_core_recommendation() -> None:
    """The artifact is a core EvalRecommendation (no domain type defined here)."""
    rec = build_recommendation(_inputs())
    assert isinstance(rec, EvalRecommendation)
    assert rec.tenant_id == _TENANT
    assert rec.recommended_model == "cheap-1"
    assert rec.incumbent_model == "big-1"
    assert rec.candidate_model == "cheap-1"


def test_parity_carries_95_ci() -> None:
    """The recommendation carries a 95% CI on the parity (the significance layer §8.6)."""
    rec = build_recommendation(_inputs())
    low, high = rec.parity_ci95
    assert isinstance(low, Decimal)
    assert isinstance(high, Decimal)
    assert Decimal("0") <= low <= high <= Decimal("1")


def test_report_exposes_typed_decision_cost_and_sample_evidence() -> None:
    """Consumers must not parse methodology text to render the decision."""
    rec = build_recommendation(_inputs())

    assert rec.case_count == 20
    assert rec.parity == Decimal("0.9")
    assert rec.incumbent_observed_usd == Decimal("1000.00")
    assert rec.candidate_repriced_usd == Decimal("250.00")
    assert rec.estimated_savings_usd == Decimal("750.00")
    assert rec.decision_reason == "recommend"


def test_latency_percentiles_monotone() -> None:
    """Latency p50 <= p95 <= p99 on the artifact."""
    rec = build_recommendation(_inputs())
    assert rec.latency_p50_ms is not None
    assert rec.latency_p95_ms is not None
    assert rec.latency_p99_ms is not None
    assert rec.latency_p50_ms <= rec.latency_p95_ms <= rec.latency_p99_ms
    assert rec.incumbent_latency_p50_ms == 100.0
    assert rec.incumbent_latency_p95_ms == 200.0
    assert rec.incumbent_latency_p99_ms == 300.0


def test_latency_constraint_blocks_candidate_over_the_users_p95_limit() -> None:
    """A 5% slowdown budget is a recommendation gate, not presentation metadata."""
    rec = build_recommendation(
        _inputs(
            incumbent_latency=Percentiles(p50=100.0, p95=200.0, p99=300.0),
            candidate_latency=Percentiles(p50=105.0, p95=211.0, p99=320.0),
            max_latency_factor=Decimal("1.05"),
        )
    )

    assert rec.recommended_model is None
    assert rec.max_latency_factor == Decimal("1.05")
    assert rec.latency_constraint_met is False
    assert "latency_above_limit" in rec.methodology


def test_latency_constraint_passes_candidate_within_the_users_p95_limit() -> None:
    rec = build_recommendation(
        _inputs(
            incumbent_latency=Percentiles(p50=100.0, p95=200.0, p99=300.0),
            candidate_latency=Percentiles(p50=104.0, p95=210.0, p99=315.0),
            max_latency_factor=Decimal("1.05"),
        )
    )

    assert rec.recommended_model == "cheap-1"
    assert rec.latency_constraint_met is True


def test_latency_constraint_refuses_to_guess_when_speed_is_unmeasured() -> None:
    rec = build_recommendation(_inputs(candidate_latency=None, max_latency_factor=Decimal("1.05")))

    assert rec.recommended_model is None
    assert rec.latency_constraint_met is None
    assert "latency_unknown" in rec.methodology


def test_sample_disagreements_present() -> None:
    """Disagreements (where the candidate differed) are recorded — the trust-builder (§8.6)."""
    grades = [
        _grade("agree", passed=True, inc="x", cand="x"),
        _grade("differ", passed=False, inc="x", cand="y"),
    ]
    rec = build_recommendation(_inputs(grades=grades))
    case_ids = {d["case_id"] for d in rec.sample_disagreements}
    assert "differ" in case_ids
    assert "agree" not in case_ids


def test_gap_distribution_per_cohort() -> None:
    """gap_distribution counts failures per cohort across the graded set (§8.6)."""
    grades = [
        _grade("a", passed=False, cohort="enterprise"),
        _grade("b", passed=False, cohort="enterprise"),
        _grade("c", passed=False, cohort="smb"),
        _grade("d", passed=True, cohort="smb"),
    ]
    rec = build_recommendation(_inputs(grades=grades))
    assert rec.gap_distribution["enterprise"] == 2
    assert rec.gap_distribution["smb"] == 1


def test_pareto_dominated_flag_serialized() -> None:
    """The Pareto frontier is serialized with each point's dominated flag (§8.6)."""
    rec = build_recommendation(_inputs())
    dom = {p["model"]: p["dominated"] for p in rec.pareto_frontier}
    assert dom["cheap-1"] is False
    assert dom["dom"] is True


def test_auto_switch_is_false() -> None:
    """The artifact never auto-switches — auto_switch is Literal[False] (§8.6)."""
    rec = build_recommendation(_inputs())
    assert rec.auto_switch is False


def test_grade_reflects_label_source() -> None:
    """A judge-rung recommendation is capped at directional (grade_cap_invariant)."""
    grades = [_grade(f"c{i}", passed=True, label_source=LabelSource.LLM_JUDGE) for i in range(20)]
    rec = build_recommendation(_inputs(grades=grades))
    assert rec.label_source is LabelSource.LLM_JUDGE
    assert rec.grade is EvalGrade.DIRECTIONAL


def test_reliable_grade_off_outcome_label() -> None:
    """An outcome-label recommendation may be reliable (the top rung)."""
    rec = build_recommendation(_inputs())
    assert rec.grade is EvalGrade.RELIABLE


def test_methodology_records_label_source_and_human_count() -> None:
    """The methodology string records the label source and the human-label count (§8.6)."""
    grades = [_grade("human", passed=True, label_source=LabelSource.HUMAN_LABELED)]
    rec = build_recommendation(_inputs(grades=grades))
    assert "human_labeled" in rec.methodology
    assert "60" in rec.methodology


def test_observed_reprice_delta_present_without_claiming_monthly_volume() -> None:
    """The methodology reports only the measured window; it cannot invent monthly volume."""
    rec = build_recommendation(_inputs())
    assert "estimated_savings_usd=750.00" in rec.methodology
    assert "monthly" not in rec.methodology


def test_report_exposes_experiment_cost_breakdown_and_completeness() -> None:
    inputs = _inputs()
    rec = build_recommendation(
        replace(
            inputs,
            experiment_cost_usd=Decimal("0.0123"),
            experiment_cost_breakdown={"deepseek/flash": Decimal("0.0100")},
            experiment_cost_complete=False,
            experiment_cost_note="judge usage unavailable",
        )
    )

    assert rec.experiment_cost_usd == Decimal("0.0123")
    assert rec.experiment_cost_breakdown["deepseek/flash"] == Decimal("0.0100")
    assert rec.experiment_cost_complete is False
    assert "judge usage unavailable" in rec.experiment_cost_note


def test_candidate_is_not_recommended_when_parity_is_below_the_floor() -> None:
    """A tested candidate is not a winner merely because the funnel finished."""
    grades = [_grade(f"p{i}", passed=True) for i in range(6)] + [
        _grade(f"f{i}", passed=False) for i in range(4)
    ]
    rec = build_recommendation(_inputs(grades=grades))
    assert rec.recommended_model is None
    assert rec.candidate_model == "cheap-1"
    assert "quality_below_floor" in rec.methodology


def test_candidate_is_not_recommended_without_proven_savings() -> None:
    grades = [_grade(f"p{i}", passed=True) for i in range(10)]
    rec = build_recommendation(
        _inputs(grades=grades, incumbent_usd=Decimal("1"), candidate_usd=Decimal("1.1"))
    )
    assert rec.recommended_model is None
    assert "not_cheaper" in rec.methodology


def test_candidate_is_recommended_only_after_quality_and_cost_both_pass() -> None:
    grades = [_grade(f"p{i}", passed=True) for i in range(9)] + [_grade("f", passed=False)]
    rec = build_recommendation(_inputs(grades=grades))
    assert rec.recommended_model == "cheap-1"


def test_actual_grade_source_is_derived_from_cases_not_the_requested_rung() -> None:
    grades = [_grade("judge", passed=True, label_source=LabelSource.LLM_JUDGE)]
    rec = build_recommendation(_inputs(grades=grades))
    assert rec.label_source is LabelSource.LLM_JUDGE
    assert rec.grade is EvalGrade.DIRECTIONAL


# ---------------------------------------------------------------- render_markdown


def test_markdown_derives_from_json_source_of_truth() -> None:
    """render_markdown derives strictly from the recommendation JSON (source of truth, §8.6)."""
    rec = build_recommendation(_inputs())
    md = render_markdown(rec)
    # values present in the JSON appear in the markdown
    payload = json.loads(rec.model_dump_json())
    assert payload["recommended_model"] in md
    assert payload["incumbent_model"] in md
    assert "auto_switch" in md.lower() or "never auto" in md.lower()


def test_markdown_shows_confidence_grade() -> None:
    """The markdown surfaces the reliable/directional confidence label."""
    judge_grades = [
        _grade(f"c{i}", passed=True, label_source=LabelSource.LLM_JUDGE) for i in range(20)
    ]
    rec = build_recommendation(_inputs(grades=judge_grades))
    md = render_markdown(rec)
    assert "directional" in md.lower()


def test_markdown_compares_candidate_and_incumbent_speed_and_constraint() -> None:
    rec = build_recommendation(_inputs(max_latency_factor=Decimal("1.05")))

    md = render_markdown(rec)

    assert "Candidate latency" in md
    assert "Incumbent latency" in md
    assert "1.05" in md


def test_markdown_renders_no_switch_when_recommended_none() -> None:
    """When no model wins, the markdown clearly renders 'no switch' (never a fake win, §8.6)."""
    rec = build_recommendation(_inputs(candidate_usd=None))
    md = render_markdown(rec)
    assert "no switch" in md.lower() or "no recommended" in md.lower()
    assert rec.recommended_model is None


def test_recommendation_json_is_stable_source_of_truth() -> None:
    """The artifact serializes deterministically — the diffable JSON source of truth (§8.6).

    The core EvalRecommendation is strict (tuple fields), so it deliberately does not
    round-trip a JSON *array* back through strict validation; what the report relies
    on is a stable, complete JSON dump that the markdown derives from.
    """
    rec = build_recommendation(_inputs())
    first = rec.model_dump_json()
    second = rec.model_dump_json()
    assert first == second  # deterministic
    payload = json.loads(first)
    # the artifact carries every §8.6 field
    for field in (
        "recommended_model",
        "incumbent_model",
        "grade",
        "label_source",
        "parity_ci95",
        "latency_p50_ms",
        "latency_p95_ms",
        "latency_p99_ms",
        "sample_disagreements",
        "gap_distribution",
        "pareto_frontier",
        "methodology",
        "auto_switch",
    ):
        assert field in payload
    assert payload["auto_switch"] is False
