"""Candidate replay is provider-specific and never borrowed from the judge."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return (
        'cast("CandidateRunner", self.provider)' in subject
        or "candidate_runner_factory=ProviderCandidateRunnerFactory" not in subject
    )


def _negative_fixture() -> object:
    return 'runner = cast("CandidateRunner", self.provider)'


def _foundation_subject() -> object:
    service = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/service.py").read_text()
    app = (REPO_ROOT / "apps/server/src/valuemaxx/server/app.py").read_text()
    return f"{service}\n{app}"


RULE = Rule(
    name="candidate_replay_not_judge_coupled",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="provider-agnostic-replay",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
