"""What the customer's own suite is allowed to conclude about a candidate."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    CustomerEvalRunResult,
    EvalArmResult,
    EvalAssertionKind,
    EvalAssertionResult,
    EvalCaseResult,
    EvalNotEvaluatedReason,
)
from valuemaxx.eval.gate import decide_eval_gate

_TENANT = TenantId(UUID("11111111-1111-1111-1111-111111111111"))


def _case(case_id: str, *, passed: bool) -> EvalCaseResult:
    return EvalCaseResult(
        case_id=case_id,
        passed=passed,
        assertions=(
            EvalAssertionResult(
                kind=EvalAssertionKind.DETERMINISTIC, passed=passed, detail="contains"
            ),
        ),
    )


def _run(incumbent: list[bool], candidate: list[bool]) -> CustomerEvalRunResult:
    return CustomerEvalRunResult(
        tenant_id=_TENANT,
        job_id="job_1",
        arms=(
            EvalArmResult(
                variant="incumbent",
                cases=tuple(_case(f"c{i}", passed=p) for i, p in enumerate(incumbent)),
            ),
            EvalArmResult(
                variant="candidate",
                cases=tuple(_case(f"c{i}", passed=p) for i, p in enumerate(candidate)),
            ),
        ),
    )


def test_a_candidate_that_matches_the_incumbent_passes() -> None:
    outcome = decide_eval_gate(_run([True, True, True, True], [True, True, True, True]))
    assert outcome.passed is True
    assert outcome.blocks_recommendation is False


def test_a_candidate_slightly_worse_but_inside_the_margin_passes() -> None:
    """An eval suite is a sample. Demanding an exact match would reject on noise."""
    incumbent = [True] * 10
    candidate = [True] * 9 + [False]
    outcome = decide_eval_gate(_run(incumbent, candidate), margin=Decimal("0.15"))
    assert outcome.passed is True
    assert outcome.candidate_pass_rate == Decimal("0.9000")


def test_a_candidate_outside_the_margin_fails() -> None:
    incumbent = [True] * 10
    candidate = [True] * 5 + [False] * 5
    outcome = decide_eval_gate(_run(incumbent, candidate), margin=Decimal("0.05"))
    assert outcome.passed is False
    assert outcome.reason == "below_margin"
    assert outcome.blocks_recommendation is True


def test_a_zero_margin_demands_at_least_parity() -> None:
    incumbent = [True] * 4
    candidate = [True] * 3 + [False]
    assert decide_eval_gate(_run(incumbent, candidate), margin=Decimal(0)).passed is False


# --- non-results ----------------------------------------------------------------------


def test_a_non_result_is_never_a_pass() -> None:
    """A timeout says nothing about the candidate, so it must not clear it."""
    result = CustomerEvalRunResult(
        tenant_id=_TENANT, job_id="job_1", not_evaluated=EvalNotEvaluatedReason.TIMED_OUT
    )
    outcome = decide_eval_gate(result)
    assert outcome.passed is None
    assert outcome.evaluated is False
    assert outcome.reason == "timed_out"


def test_a_non_result_blocks_the_recommendation() -> None:
    """With evals enabled, "we could not check your suite" is not grounds to switch."""
    result = CustomerEvalRunResult(
        tenant_id=_TENANT, job_id="job_1", not_evaluated=EvalNotEvaluatedReason.DISPATCH_FAILED
    )
    assert decide_eval_gate(result).blocks_recommendation is True


def test_a_non_result_is_not_a_failing_candidate() -> None:
    """Distinct from a fail: a flaky runner must not read as "the cheaper model broke
    it", or CI noise would block every saving a team could make."""
    result = CustomerEvalRunResult(
        tenant_id=_TENANT, job_id="job_1", not_evaluated=EvalNotEvaluatedReason.DISPATCH_FAILED
    )
    assert decide_eval_gate(result).passed is not False


def test_a_red_incumbent_is_a_non_result_not_a_candidate_failure() -> None:
    """The suite fails on the config they already run, so it is measuring something
    other than the candidate."""
    outcome = decide_eval_gate(_run([False, False], [False, False]))
    assert outcome.passed is None
    assert outcome.reason == "incumbent_suite_red"


def test_a_partly_red_suite_is_still_a_valid_control() -> None:
    """Only a suite that passes NOTHING is uninformative. A 60%-passing suite is a
    perfectly good baseline to hold a candidate against."""
    incumbent = [True, True, True, False, False]
    candidate = [True, True, True, False, False]
    outcome = decide_eval_gate(_run(incumbent, candidate))
    assert outcome.evaluated is True
    assert outcome.passed is True
    assert outcome.incumbent_pass_rate == Decimal("0.6000")


def test_arms_verified_rides_through_to_the_verdict() -> None:
    """A pass without it rests on the harness having genuinely called the candidate."""
    outcome = decide_eval_gate(_run([True], [True]), arms_verified=True)
    assert outcome.arms_verified is True
    assert decide_eval_gate(_run([True], [True])).arms_verified is False


def test_only_cases_both_arms_ran_are_compared() -> None:
    """A case the candidate never ran is not evidence about the candidate."""
    result = CustomerEvalRunResult(
        tenant_id=_TENANT,
        job_id="job_1",
        arms=(
            EvalArmResult(
                variant="incumbent",
                cases=(_case("a", passed=True), _case("b", passed=False)),
            ),
            EvalArmResult(variant="candidate", cases=(_case("a", passed=True),)),
        ),
    )
    outcome = decide_eval_gate(result)
    assert outcome.paired_cases == 1
    assert outcome.incumbent_pass_rate == Decimal("1.0000")
