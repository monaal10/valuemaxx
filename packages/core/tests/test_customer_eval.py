"""Customer-eval job/result contract — the shapes that cannot lie about a run."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from valuemaxx.core.enums import LABEL_SOURCE_STRENGTH, LabelSource
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    CustomerEvalJob,
    CustomerEvalRunResult,
    EvalArmResult,
    EvalAssertionKind,
    EvalAssertionResult,
    EvalCaseResult,
    EvalJobArm,
    EvalNotEvaluatedReason,
)

_TENANT = TenantId(uuid4())
_DEADLINE = datetime(2026, 8, 31, 12, 40, tzinfo=UTC)


def _job(**over: object) -> CustomerEvalJob:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "job_id": "job_1",
        "experiment_id": "exp_1",
        "call_site_id": "cs_1",
        "arms": (
            EvalJobArm(variant="incumbent", config_identity="a" * 64),
            EvalJobArm(variant="candidate", config_identity="b" * 64),
        ),
        "gateway_url": "https://gw.valuemaxx.dev",
        "result_url": "https://api.valuemaxx.dev/v1/eval-runs/job_1",
        "deadline": _DEADLINE,
    }
    kwargs.update(over)
    return CustomerEvalJob(**kwargs)  # type: ignore[arg-type]


def _case(
    case_id: str, *, passed: bool = True, kind: EvalAssertionKind | None = None
) -> EvalCaseResult:
    assertions = () if kind is None else (EvalAssertionResult(kind=kind, passed=passed),)
    return EvalCaseResult(case_id=case_id, passed=passed, assertions=assertions)


def _result(**over: object) -> CustomerEvalRunResult:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "job_id": "job_1",
        "arms": (
            EvalArmResult(variant="incumbent", cases=(_case("c1"), _case("c2"))),
            EvalArmResult(variant="candidate", cases=(_case("c1"), _case("c2"))),
        ),
    }
    kwargs.update(over)
    return CustomerEvalRunResult(**kwargs)  # type: ignore[arg-type]


def test_customer_eval_is_a_rung_that_can_never_be_reliable() -> None:
    """A customer suite proves their PROXY for the outcome held, not the outcome."""
    from valuemaxx.domain.eval.models import _RELIABLE_LABEL_SOURCES

    assert LabelSource.CUSTOMER_EVAL in LabelSource
    assert LabelSource.CUSTOMER_EVAL not in _RELIABLE_LABEL_SOURCES


def test_a_job_needs_at_least_two_distinctly_named_arms() -> None:
    """One arm compares nothing; a duplicate variant makes the served arm unknowable."""
    with pytest.raises(ValidationError):
        _job(arms=(EvalJobArm(variant="candidate", config_identity="b" * 64),))
    with pytest.raises(ValidationError):
        _job(
            arms=(
                EvalJobArm(variant="same", config_identity="a" * 64),
                EvalJobArm(variant="same", config_identity="b" * 64),
            )
        )


def test_a_job_deadline_must_be_tz_aware() -> None:
    with pytest.raises(ValidationError):
        _job(deadline=datetime(2026, 8, 31, 12, 40))


def test_paired_cases_are_the_intersection_of_the_arms() -> None:
    """Only a case both arms ran is comparable; the rest are reported, not compared."""
    result = _result(
        arms=(
            EvalArmResult(variant="incumbent", cases=(_case("c1"), _case("c2"))),
            EvalArmResult(variant="candidate", cases=(_case("c2"), _case("c3"))),
        )
    )
    assert result.paired_case_ids == frozenset({"c2"})


def test_a_deciding_result_must_have_something_to_decide_on() -> None:
    """No shared case means no comparison, so it cannot be a completed run."""
    with pytest.raises(ValidationError):
        _result(
            arms=(
                EvalArmResult(variant="incumbent", cases=(_case("c1"),)),
                EvalArmResult(variant="candidate", cases=(_case("c2"),)),
            )
        )


def test_not_evaluated_carries_a_reason_and_no_arms() -> None:
    """`not_evaluated` is a state with a cause, never a silent empty result."""
    unrun = CustomerEvalRunResult(
        tenant_id=_TENANT,
        job_id="job_1",
        arms=(),
        not_evaluated=EvalNotEvaluatedReason.TIMED_OUT,
    )
    assert unrun.decided is False
    # An empty result with no reason is unrepresentable.
    with pytest.raises(ValidationError):
        CustomerEvalRunResult(tenant_id=_TENANT, job_id="job_1", arms=())
    # So is claiming a reason while also reporting arms to grade.
    with pytest.raises(ValidationError):
        _result(not_evaluated=EvalNotEvaluatedReason.TIMED_OUT)


def test_a_rubric_assertion_pulls_the_suite_down_to_the_judge_rung() -> None:
    """Exact checks earn the customer_eval rung; an LLM scoring an LLM does not."""
    exact = _result(
        arms=(
            EvalArmResult(
                variant="incumbent", cases=(_case("c1", kind=EvalAssertionKind.DETERMINISTIC),)
            ),
            EvalArmResult(
                variant="candidate", cases=(_case("c1", kind=EvalAssertionKind.DETERMINISTIC),)
            ),
        )
    )
    assert exact.label_source is LabelSource.CUSTOMER_EVAL

    mixed = _result(
        arms=(
            EvalArmResult(
                variant="incumbent",
                cases=(
                    _case("c1", kind=EvalAssertionKind.DETERMINISTIC),
                    _case("c2", kind=EvalAssertionKind.RUBRIC),
                ),
            ),
            EvalArmResult(
                variant="candidate",
                cases=(
                    _case("c1", kind=EvalAssertionKind.DETERMINISTIC),
                    _case("c2", kind=EvalAssertionKind.RUBRIC),
                ),
            ),
        )
    )
    assert mixed.label_source is LabelSource.LLM_JUDGE
    assert mixed.confidence_distribution == {
        LabelSource.CUSTOMER_EVAL: 1,
        LabelSource.LLM_JUDGE: 1,
    }


def test_a_case_id_appears_once_per_arm() -> None:
    """A repeated case id makes 'did it pass' ambiguous."""
    with pytest.raises(ValidationError):
        EvalArmResult(variant="incumbent", cases=(_case("c1"), _case("c1")))


def test_every_rung_is_ranked() -> None:
    """A new rung with no strength is a KeyError at report time, so rank them here."""
    assert set(LABEL_SOURCE_STRENGTH) == set(LabelSource)
    assert (
        LABEL_SOURCE_STRENGTH[LabelSource.LLM_JUDGE]
        < LABEL_SOURCE_STRENGTH[LabelSource.CUSTOMER_EVAL]
        < LABEL_SOURCE_STRENGTH[LabelSource.HUMAN_LABELED]
    )
