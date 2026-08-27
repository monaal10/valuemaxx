"""Gateway telemetry uses provider-total input and acknowledges only accepted writes."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return (
        "GEN_AI_USAGE_INPUT_TOKENS]: tokens.inputUncached" in subject
        or "GEN_AI_USAGE_INPUT_TOKENS]: totalInput(tokens)" not in subject
        or "response.ok" not in subject
        or "response.status >= 500" not in subject
    )


def _negative_fixture() -> object:
    return "GEN_AI_USAGE_INPUT_TOKENS]: tokens.inputUncached"


def _foundation_subject() -> object:
    report = (REPO_ROOT / "gateway" / "src" / "report.ts").read_text()
    outcome = (REPO_ROOT / "gateway" / "src" / "index.ts").read_text()
    return f"{report}\n{outcome}"


RULE = Rule(
    name="gateway_telemetry_contract",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="gateway-reliable-telemetry",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
