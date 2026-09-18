"""The proxy changes a request in exactly two ways, and no third may appear.

Invariant 2 is the reason a customer can point production traffic at this gateway.
It survived one carve-out for experiment arms and a second for OpenRouter billing
metadata, each argued on its own merits. The failure mode is not a bad third
exception, it is a plausible one added without the argument, so the set is pinned:
every key this proxy may write into a caller's body is listed here.
"""

from __future__ import annotations

import ast

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind

# The three experiment levers, in every provider spelling they are written under, plus
# the one billing-metadata field. `model` is itself; maxTokens becomes `max_tokens`
# (OpenAI/Anthropic) or `maxOutputTokens` inside `generationConfig` (Gemini);
# reasoningEffort becomes `reasoning_effort`, `effort` inside `output_config`, or
# `thinkingLevel` inside `thinkingConfig`. A key outside this set is a third exception
# to invariant 2 and needs the argument made, not just the code written.
_ALLOWED_WRITES = frozenset(
    {
        "model",
        "max_tokens",
        "maxOutputTokens",
        "generationConfig",
        "reasoning_effort",
        "effort",
        "output_config",
        "thinkingLevel",
        "thinkingConfig",
        "usage",
    }
)


def _written_keys(source: str) -> set[str]:
    """String-literal subscript assignments into a dict, e.g. patched["usage"] = ..."""
    written: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Subscript)
                and isinstance(target.slice, ast.Constant)
                and isinstance(target.slice.value, str)
            ):
                written.add(target.slice.value)
    return written


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    try:
        return not _written_keys(subject) <= _ALLOWED_WRITES
    except SyntaxError:
        return True


def _negative_fixture() -> object:
    return 'def patch(b):\n    b["temperature"] = 0.0\n    return b\n'


def _foundation_subject() -> object:
    return (REPO_ROOT / "apps/gateway/src/valuemaxx/gateway/config.py").read_text()


RULE = Rule(
    name="request_mutation_is_bounded",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="observe-only-gateway",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
