"""A System One judge grades and does nothing else.

Jev returns typed decisions and emits no text at all. Wiring it into the replay or
tokenizer seam would not raise: it would hand the funnel empty candidate outputs,
which then score against parity and surface as "the cheaper model regressed". That
is our bug wearing a measurement's clothes, and it is exactly the failure this
codebase exists to make impossible. So the class stays judge-only by construction
and this rule keeps it that way.
"""

from __future__ import annotations

import ast

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind

_JUDGE_CLASS = "JevEvalProvider"
# grade() is the whole surface. Dunders and private helpers are free.
_ALLOWED_PUBLIC_METHODS = frozenset({"grade"})
# The seams a text-generating provider fills, which a System One model cannot.
_GENERATION_SEAMS = ("complete", "count_input_tokens", "sample_output_tokens", "count_tokens")


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    try:
        tree = ast.parse(subject)
    except SyntaxError:
        return True
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != _JUDGE_CLASS:
            continue
        for item in node.body:
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            name = item.name
            if name.startswith("_"):
                continue
            if name in _GENERATION_SEAMS or name not in _ALLOWED_PUBLIC_METHODS:
                return True
    return False


def _negative_fixture() -> object:
    return (
        "class JevEvalProvider:\n"
        "    def grade(self, *, prediction, reference, rubric): ...\n"
        "    def complete(self, *, model, prompt): return ''\n"
    )


def _foundation_subject() -> object:
    return (REPO_ROOT / "packages/eval/src/valuemaxx/eval/providers.py").read_text()


RULE = Rule(
    name="system_one_judge_is_judge_only",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="system-one-judge",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
