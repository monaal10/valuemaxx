"""An eval completion is not itself a model recommendation."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return not all(
        marker in subject
        for marker in (
            "quality_passed and cheaper",
            'return "quality_below_floor"',
            'return "cost_unknown"',
            "incumbent_observed_usd",
            "candidate_repriced_usd",
            "candidate_latency=(",
            "incumbent_latency=(",
        )
    )


def _negative_fixture() -> object:
    return "recommended_model = candidate_model  # funnel completed"


def _foundation_subject() -> object:
    report = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/report.py").read_text()
    service = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/service.py").read_text()
    return f"{report}\n{service}"


RULE = Rule(
    name="eval_recommendation_requires_evidence",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="eval-recommendation-honesty",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
