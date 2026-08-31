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


def _foundation_subject() -> object:
    service = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/service.py").read_text()
    gateway = (REPO_ROOT / "apps/gateway/src/valuemaxx/gateway/config.py").read_text()
    providers = (REPO_ROOT / "packages/eval/src/valuemaxx/eval/providers.py").read_text()
    return f"{service}\n{gateway}\n{providers}"


RULE = Rule(
    name="replay_workload_scoped",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="workload-scoped-replay",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
