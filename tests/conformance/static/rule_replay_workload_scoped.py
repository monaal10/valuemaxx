"""Replay retains request semantics and excludes unrelated/unconfirmed traffic."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return not all(
        marker in subject
        for marker in (
            "incumbent_model=incumbent_model",
            "call_site_id=call_site_id",
            "eligible_run_ids=eligible_run_ids",
            "SignalClass.OUTCOME_CONFIRMED",
            "BindingTier.EXACT",
            "PreparedRequest(body=body, variant=None, applied=False)",
            "_openai_replay_body(model=model, captured=prompt)",
            "_anthropic_replay_body(model=model, captured=prompt)",
        )
    )


def _negative_fixture() -> object:
    return "samples = parse_samples(raw_record_repo.list_recent(tenant_id, 30))"


_SUBJECT_PATHS = (
    "packages/eval/src/valuemaxx/eval/service.py",
    "packages/eval/src/valuemaxx/eval/providers.py",
    # Present in the open-source repo, an installed dependency in this one. Read it
    # when it is here rather than requiring it: a rule whose subject spans two repos
    # has to be able to run in each.
    "apps/gateway/src/valuemaxx/gateway/config.py",
)


def _foundation_subject() -> object:
    present = [REPO_ROOT / p for p in _SUBJECT_PATHS]
    return "\n".join(p.read_text() for p in present if p.is_file())


RULE = Rule(
    name="replay_workload_scoped",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="workload-scoped-replay",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
