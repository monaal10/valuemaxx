"""dev_credential_never_deployed —
a synthesized dev credential is gated on the local database (owner SERVER/AUTH).

FOUND IN PRODUCTION: `x-api-key: dev` authenticated against the live app. The zero-config
fallback fired whenever no ingest key was CONFIGURED, and nobody had configured any — so
a Postgres deployment reachable from the internet accepted a key printed in this
repository and served the dev tenant to whoever sent it.

The CLASS of bug is broader than that one line: any convenience that manufactures a
credential must be conditioned on the deployment actually being local, never merely on
the real thing being absent. "Nobody configured a secret" is the state a fresh
production deployment is in, so treating absence as permission to invent one is exactly
backwards.

The guardrail: in ``settings.py``, every ``return`` of an expression mentioning a
``DEV_*`` credential constant must sit inside a branch that also consults the database
URL. ``flags_violation`` AST-scans for a function that returns a DEV_ constant without
any ``database_url`` reference anywhere in that function — the negative fixture is the
shape this bug actually had, and the foundation subject is the real settings module.
"""

from __future__ import annotations

import ast

from tests.conformance.astutil import package_src
from tests.conformance.rulebase import Rule, RuleKind

_DEV_PREFIX = "DEV_"
_LOCALITY_MARKER = "database_url"


def _returns_a_dev_credential(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """True iff this function ever returns an expression naming a DEV_* constant."""
    for node in ast.walk(fn):
        if not isinstance(node, ast.Return) or node.value is None:
            continue
        for inner in ast.walk(node.value):
            if isinstance(inner, ast.Name) and inner.id.startswith(_DEV_PREFIX):
                return True
    return False


def _consults_locality(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """True iff this function reads the database URL — directly or via a helper.

    A helper call counts: the check reads better factored out, and requiring the
    attribute access inline would push people to inline it back for the wrong reason.
    """
    for node in ast.walk(fn):
        if isinstance(node, ast.Attribute) and _LOCALITY_MARKER in node.attr:
            return True
        if isinstance(node, ast.Name) and _LOCALITY_MARKER in node.id:
            return True
        if isinstance(node, ast.Call):
            target = node.func
            if isinstance(target, ast.Attribute) and "local" in target.attr.lower():
                return True
    return False


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    tree = ast.parse(subject)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            _returns_a_dev_credential(node) and not _consults_locality(node)
        ):
            return True
    return False


def _negative_fixture() -> object:
    """The exact shape the production bug had: absence of config read as permission."""
    return (
        "DEV_INGEST_KEY = 'dev'\n"
        "DEV_TENANT_ID = 'x'\n"
        "class S:\n"
        "    def resolved_ingest_keys(self):\n"
        "        if self.ingest_keys:\n"
        "            return dict(self.ingest_keys)\n"
        "        return {DEV_INGEST_KEY: DEV_TENANT_ID}\n"
    )


def _foundation_subject() -> object:
    return (package_src("server", app=True) / "settings.py").read_text()


RULE = Rule(
    name="dev_credential_never_deployed",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="SERVER",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
