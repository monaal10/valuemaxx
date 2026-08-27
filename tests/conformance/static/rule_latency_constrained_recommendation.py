"""A requested latency budget is measured on matched traffic and gates the verdict."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return not all(
        marker in subject
        for marker in (
            "candidate_latency_ms.append(elapsed_ms)",
            "successful_run_ids",
            "event.latency_ms is not None",
            "latency_eligible",
            'return "latency_unknown"',
            'return "latency_above_limit"',
            "max_latency_factor=request.max_latency_factor",
        )
    )


def _negative_fixture() -> object:
    return "recommended_model = candidate_model  # latency shown later but never gated"


def _foundation_subject() -> object:
    replay = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/replay.py").read_text()
    service = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/service.py").read_text()
    report = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/report.py").read_text()
    capabilities = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/capabilities.py").read_text()
    return f"{replay}\n{service}\n{report}\n{capabilities}"


RULE = Rule(
    name="latency_constrained_recommendation",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="latency-aware-eval",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
