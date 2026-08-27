"""Metric business arithmetic preserves Decimal precision; presentation rounds."""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    start = subject.find("def _ratio(")
    if start < 0:
        return True
    end = subject.find("\ndef ", start + 1)
    ratio = subject[start:] if end < 0 else subject[start:end]
    return ".quantize(" in ratio


def _negative_fixture() -> object:
    return "def _ratio(a, b):\n    return (a / b).quantize(Decimal('0.01'))\n"


def _foundation_subject() -> object:
    return (
        REPO_ROOT / "packages" / "metrics" / "src" / "valuemaxx" / "metrics" / "executor.py"
    ).read_text()


RULE = Rule(
    name="metric_ratio_precision",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="metric-precision",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
