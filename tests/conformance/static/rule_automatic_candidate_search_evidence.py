"""Automatic search may shortlist by price but wins only through live workload evidence."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return not all(
        marker in subject
        for marker in (
            "discover_switch_candidates(",
            "build_replay_case_set_for(",
            "persist=False",
            "rec.recommended_model is not None",
            "len(tested) >= max_candidates",
            "selection=automatic",
        )
    )


def _negative_fixture() -> object:
    return "winner = min(cheaper_candidates, key=lambda candidate: candidate.cost)"


def _foundation_subject() -> object:
    return (REPO_ROOT / "packages/eval/src/valuemaxx/eval/service.py").read_text()


RULE = Rule(
    name="automatic_candidate_search_evidence",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="automatic-candidate-search",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
