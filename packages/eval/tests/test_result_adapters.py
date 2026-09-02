"""Adapters from a customer harness's own output to the canonical result."""

from __future__ import annotations

import json

import pytest
from valuemaxx.domain.eval import EvalAssertionKind
from valuemaxx.eval.errors import UnsupportedEvalFormatError
from valuemaxx.eval.result_adapters import parse_eval_output, parse_promptfoo_results


def _promptfoo(*results: dict[str, object]) -> str:
    return json.dumps({"evalId": "e1", "results": {"version": 3, "results": list(results)}})


def _row(
    idx: int,
    *,
    success: bool = True,
    description: str | None = None,
    components: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    row: dict[str, object] = {
        "testIdx": idx,
        "success": success,
        "score": 1.0 if success else 0.0,
        "testCase": {} if description is None else {"description": description},
    }
    if components is not None:
        row["gradingResult"] = {"pass": success, "componentResults": components}
    return row


def _component(assertion_type: str, *, passed: bool = True) -> dict[str, object]:
    return {"pass": passed, "assertion": {"type": assertion_type}}


def test_a_named_test_keeps_its_name_as_the_case_id() -> None:
    """A description is stable across arms and readable in a report; prefer it."""
    arm = parse_promptfoo_results(_promptfoo(_row(0, description="refuses to invent a title")))
    assert [case.case_id for case in arm] == ["refuses to invent a title"]


def test_an_unnamed_test_falls_back_to_its_index() -> None:
    """Both arms run the same commit and the same file, so the index pairs correctly.

    It is not stable across a suite EDIT, which is exactly why the baseline
    fingerprint includes the suite hash.
    """
    arm = parse_promptfoo_results(_promptfoo(_row(0), _row(1)))
    assert [case.case_id for case in arm] == ["idx:0", "idx:1"]


def test_exact_assertions_and_model_graded_ones_are_told_apart() -> None:
    """The kind drives the rung, so `contains` and `llm-rubric` cannot be merged."""
    arm = parse_promptfoo_results(
        _promptfoo(
            _row(0, description="a", components=[_component("contains"), _component("regex")]),
            _row(1, description="b", components=[_component("llm-rubric")]),
        )
    )
    assert [a.kind for a in arm[0].assertions] == [
        EvalAssertionKind.DETERMINISTIC,
        EvalAssertionKind.DETERMINISTIC,
    ]
    assert [a.kind for a in arm[1].assertions] == [EvalAssertionKind.RUBRIC]


def test_customer_code_assertions_are_exact_not_judged() -> None:
    """`javascript`/`python` run THEIR code. We never execute it - we read its verdict."""
    arm = parse_promptfoo_results(
        _promptfoo(_row(0, description="a", components=[_component("javascript")]))
    )
    assert arm[0].assertions[0].kind is EvalAssertionKind.DETERMINISTIC


def test_an_unknown_assertion_type_is_graded_down_not_guessed_up() -> None:
    """An unrecognised type can only LOWER the claimed rung, never raise it."""
    arm = parse_promptfoo_results(
        _promptfoo(_row(0, description="a", components=[_component("some-future-grader")]))
    )
    assert arm[0].assertions[0].kind is EvalAssertionKind.RUBRIC


def test_a_failing_case_is_carried_through_as_failing() -> None:
    arm = parse_promptfoo_results(
        _promptfoo(
            _row(
                0, description="a", success=False, components=[_component("contains", passed=False)]
            )
        )
    )
    assert arm[0].passed is False
    assert arm[0].assertions[0].passed is False


def test_no_prompt_or_response_text_survives_the_adapter() -> None:
    """Only verdicts leave the customer's runner - their content is not ours to take."""
    raw = json.loads(_promptfoo(_row(0, description="a", components=[_component("contains")])))
    raw["results"]["results"][0]["response"] = {"output": "SECRET-CUSTOMER-OUTPUT"}
    raw["results"]["results"][0]["vars"] = {"input": "SECRET-CUSTOMER-PROMPT"}
    arm = parse_promptfoo_results(json.dumps(raw))
    serialized = json.dumps([case.model_dump(mode="json") for case in arm])
    assert "SECRET-CUSTOMER" not in serialized


def test_an_unreadable_or_unknown_format_is_reported_never_approximated() -> None:
    with pytest.raises(UnsupportedEvalFormatError):
        parse_promptfoo_results("{not json")
    with pytest.raises(UnsupportedEvalFormatError):
        parse_promptfoo_results(json.dumps({"nothing": "familiar"}))
    with pytest.raises(UnsupportedEvalFormatError):
        parse_eval_output("braintrust", _promptfoo(_row(0)))


def test_the_canonical_contract_is_accepted_verbatim() -> None:
    """The escape hatch: a bespoke harness emits our schema and is first-class."""
    payload = json.dumps(
        {
            "schema_version": 1,
            "cases": [
                {
                    "case_id": "c1",
                    "passed": True,
                    "assertions": [{"kind": "deterministic", "passed": True}],
                }
            ],
        }
    )
    arm = parse_eval_output("valuemaxx", payload)
    assert arm[0].case_id == "c1"
    assert arm[0].assertions[0].kind is EvalAssertionKind.DETERMINISTIC


def test_an_errored_case_is_dropped_not_scored_as_failing() -> None:
    """A provider or transport failure is a non-result, not bad model output.

    Scoring it as a failure would make an unreachable model look like one producing
    wrong answers. A dropped row does not pair, so it cannot decide anything.
    """
    raw = json.loads(_promptfoo(_row(0, description="ok"), _row(1, description="broken")))
    raw["results"]["results"][1]["error"] = "API call error: status 404"
    arm = parse_promptfoo_results(json.dumps(raw))
    assert [case.case_id for case in arm] == ["ok"]
