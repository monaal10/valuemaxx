"""Read a customer harness's own output into the canonical per-case result.

These adapters run INSIDE the customer's runner, not on our server, and that
placement is the point. A promptfoo results file carries their prompts and the
model's responses; normalising on their box means only case ids and verdicts ever
travel to us. Content capture is opt-in everywhere else in this product, and an eval
run is not a way around it.

Two rules the adapters keep:

* **Assertion kind is preserved, never flattened.** A ``contains`` check and an
  ``llm-rubric`` call decide a case in different ways and earn different rungs
  (:mod:`valuemaxx.domain.eval.customer_eval`). Merging them would let a suite of
  model-graded opinions claim the rung earned by arithmetic.
* **An unreadable format is reported, never approximated.** A shape we do not
  recognise raises :class:`~valuemaxx.eval.errors.UnsupportedEvalFormatError` instead
  of yielding a partial comparison that looks complete.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final, cast

from pydantic import ValidationError
from valuemaxx.domain.eval import EvalAssertionKind, EvalAssertionResult, EvalCaseResult
from valuemaxx.eval.errors import UnsupportedEvalFormatError

if TYPE_CHECKING:
    from collections.abc import Sequence

# Types that reach a verdict without a model: string and structural checks, and the
# customer's own `javascript`/`python` graders. We never EXECUTE those — their code
# already ran in their runner and we are reading the verdict it recorded.
_EXACT: Final[frozenset[str]] = frozenset(
    {
        "contains",
        "contains-all",
        "contains-any",
        "contains-json",
        "cost",
        "equals",
        "icontains",
        "icontains-all",
        "icontains-any",
        "is-json",
        "is-valid-openai-function-call",
        "javascript",
        "latency",
        "levenshtein",
        "not-contains",
        "not-icontains",
        "python",
        "regex",
        "starts-with",
    }
)

SUPPORTED_FORMATS: Final[frozenset[str]] = frozenset({"promptfoo", "valuemaxx"})

_CANONICAL_SCHEMA_VERSION: Final[int] = 1


def parse_eval_output(fmt: str, raw: str) -> tuple[EvalCaseResult, ...]:
    """Parse ``raw`` as the named harness format.

    Args:
        fmt: the harness that produced ``raw``; see :data:`SUPPORTED_FORMATS`.
        raw: the harness's output, verbatim.

    Returns:
        The canonical per-case results for one arm.

    Raises:
        UnsupportedEvalFormatError: the format is not supported, or ``raw`` does not
            match the shape that format is supposed to have.
    """
    if fmt == "promptfoo":
        return parse_promptfoo_results(raw)
    if fmt == "valuemaxx":
        return parse_canonical_results(raw)
    raise UnsupportedEvalFormatError(
        f"unsupported eval format {fmt!r}; supported: {sorted(SUPPORTED_FORMATS)}"
    )


def parse_promptfoo_results(raw: str) -> tuple[EvalCaseResult, ...]:
    """Parse a ``promptfoo eval -o results.json`` file into canonical case results."""
    rows = _promptfoo_rows(raw)
    # A row that ERRORED is dropped, not scored. promptfoo reports a transport or
    # provider failure as an error rather than a failing assertion, and calling it a
    # failure would make an unreachable model look like a model that produces bad
    # output. A dropped row simply does not pair, so it cannot decide anything.
    return tuple(_promptfoo_case(row) for row in rows if not _errored(row))


def parse_canonical_results(raw: str) -> tuple[EvalCaseResult, ...]:
    """Parse our own documented contract — the escape hatch for a bespoke harness."""
    payload = _object(raw)
    if payload.get("schema_version") != _CANONICAL_SCHEMA_VERSION:
        raise UnsupportedEvalFormatError(
            f"canonical results need schema_version {_CANONICAL_SCHEMA_VERSION}"
        )
    raw_cases = payload.get("cases")
    if not isinstance(raw_cases, list):
        raise UnsupportedEvalFormatError("canonical results need a `cases` array")
    cases = cast("list[object]", raw_cases)
    try:
        # Validated in JSON mode, not from the parsed dict: StrictModel is strict, so a
        # Python list never coerces to a tuple field, while a JSON array does. See the
        # note in `core.base` on why strict + JSON mode is the working combination.
        return tuple(EvalCaseResult.model_validate_json(json.dumps(case)) for case in cases)
    except (ValidationError, TypeError, ValueError) as exc:
        raise UnsupportedEvalFormatError(f"canonical results did not validate: {exc}") from exc


def assertion_kind(assertion_type: str) -> EvalAssertionKind:
    """Classify a promptfoo assertion type into the kind that sets its rung.

    An unrecognised type is treated as model-graded. That is the conservative
    direction: an unknown grader can only LOWER the rung a suite claims, never raise
    it, so a promptfoo release adding a new judge cannot quietly promote a run.
    """
    if assertion_type in _EXACT:
        return EvalAssertionKind.DETERMINISTIC
    return EvalAssertionKind.RUBRIC


def _promptfoo_rows(raw: str) -> Sequence[object]:
    payload = _object(raw)
    results = payload.get("results")
    if not isinstance(results, dict):
        raise UnsupportedEvalFormatError("promptfoo output needs a `results` object")
    rows = cast("dict[str, object]", results).get("results")
    if not isinstance(rows, list):
        raise UnsupportedEvalFormatError("promptfoo output needs `results.results` array")
    return cast("list[object]", rows)


def _errored(row: object) -> bool:
    if not isinstance(row, dict):
        return False
    fields = cast("dict[str, object]", row)
    if fields.get("error"):
        return True
    response = fields.get("response")
    return isinstance(response, dict) and bool(cast("dict[str, object]", response).get("error"))


def _promptfoo_case(row: object) -> EvalCaseResult:
    if not isinstance(row, dict):
        raise UnsupportedEvalFormatError("promptfoo result rows must be objects")
    fields = cast("dict[str, object]", row)
    return EvalCaseResult(
        case_id=_case_id(fields),
        passed=bool(fields.get("success", False)),
        score=None,
        assertions=_assertions(fields.get("gradingResult")),
    )


def _case_id(row: dict[str, object]) -> str:
    """Prefer the test's own name; fall back to its index.

    A description is stable across arms and readable in a report. An index is stable
    across arms too — both run the same commit and the same file — but NOT across an
    edit to the suite, which is why the baseline fingerprint carries the suite hash.
    """
    test_case = row.get("testCase")
    if isinstance(test_case, dict):
        description = cast("dict[str, object]", test_case).get("description")
        if isinstance(description, str) and description.strip():
            return description
    index = row.get("testIdx")
    if isinstance(index, int):
        return f"idx:{index}"
    raise UnsupportedEvalFormatError("a promptfoo result row has neither description nor testIdx")


def _assertions(grading: object) -> tuple[EvalAssertionResult, ...]:
    if not isinstance(grading, dict):
        return ()
    components = cast("dict[str, object]", grading).get("componentResults")
    if not isinstance(components, list):
        return ()
    parsed: list[EvalAssertionResult] = []
    for entry in cast("list[object]", components):
        if not isinstance(entry, dict):
            continue
        component = cast("dict[str, object]", entry)
        assertion = component.get("assertion")
        assertion_type = (
            cast("dict[str, object]", assertion).get("type")
            if isinstance(assertion, dict)
            else None
        )
        if not isinstance(assertion_type, str):
            continue
        parsed.append(
            EvalAssertionResult(
                kind=assertion_kind(assertion_type),
                passed=bool(component.get("pass", False)),
                # The assertion TYPE is ours to record; its value and the reason text
                # are the customer's content and stay on their runner.
                detail=assertion_type,
            )
        )
    return tuple(parsed)


def _object(raw: str) -> dict[str, object]:
    try:
        payload: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise UnsupportedEvalFormatError(f"eval output is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise UnsupportedEvalFormatError("eval output must be a JSON object")
    return cast("dict[str, object]", payload)
