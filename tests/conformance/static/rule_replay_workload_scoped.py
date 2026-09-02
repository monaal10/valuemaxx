"""Replay retains request semantics and excludes unrelated/unconfirmed traffic."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind

# The markers each subject file must contain, grouped by the file that owns them. Only
# the groups whose file is present are required: after the open-source split the eval
# service and the gateway live in different repos, and a concatenation of "whatever is
# here" would fail in both. Grouping keeps each side checked against its own markers.
_MARKERS_BY_PATH: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "packages/eval/src/valuemaxx/eval/service.py",
        (
            "incumbent_model=incumbent_model",
            "call_site_id=call_site_id",
            "eligible_run_ids=eligible_run_ids",
            "SignalClass.OUTCOME_CONFIRMED",
            "BindingTier.EXACT",
        ),
    ),
    (
        "packages/eval/src/valuemaxx/eval/providers.py",
        (
            "_openai_replay_body(model=model, captured=prompt)",
            "_anthropic_replay_body(model=model, captured=prompt)",
        ),
    ),
    (
        "apps/gateway/src/valuemaxx/gateway/config.py",
        ("PreparedRequest(body=body, variant=None, applied=False)",),
    ),
)

_PRESENT = tuple(
    (path, markers) for path, markers in _MARKERS_BY_PATH if (REPO_ROOT / path).is_file()
)

# A rule whose every subject went missing would pass an empty `all(...)` and guard
# nothing. That is the silent-narrowing failure the split makes possible, so it is a
# hard error at import rather than a green build.
if not _PRESENT:
    raise LookupError("replay_workload_scoped: none of its subject files is in this tree")

_REQUIRED = tuple(marker for _, markers in _PRESENT for marker in markers)


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return not all(marker in subject for marker in _REQUIRED)


def _negative_fixture() -> object:
    return "samples = parse_samples(raw_record_repo.list_recent(tenant_id, 30))"


def _foundation_subject() -> object:
    return "\n".join((REPO_ROOT / path).read_text() for path, _ in _PRESENT)


RULE = Rule(
    name="replay_workload_scoped",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="workload-scoped-replay",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
