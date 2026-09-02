"""Experiment spend comes from provider usage and retains per-model coverage."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return not all(
        marker in subject
        for marker in (
            "complete_with_usage",
            "_provider_tokens",
            "candidate_usage",
            "experiment_cost_breakdown",
            "experiment_cost_complete",
            "provider usage unavailable",
            'warning.startswith("unpriced_token_class: reasoning")',
        )
    )


def _negative_fixture() -> object:
    return "experiment_cost = number_of_cases * 0.01  # plausible constant"


def _foundation_subject() -> object:
    providers = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/providers.py").read_text()
    replay = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/replay.py").read_text()
    service = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/service.py").read_text()
    core = (REPO_ROOT / "packages/domain/src/valuemaxx/domain/eval/models.py").read_text()
    return f"{providers}\n{replay}\n{service}\n{core}"


RULE = Rule(
    name="experiment_cost_provider_usage",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="experiment-cost-accounting",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
