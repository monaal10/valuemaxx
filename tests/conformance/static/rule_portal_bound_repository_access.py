"""portal_bound_repository_access —
the server never awaits a portal-bound repository on the request loop (owner SERVER).

The store bridge owns a blocking portal running an event loop of its own, and the
async repositories it exposes create their connections there. An asyncpg connection
belongs to the loop that created it, so awaiting one of those repositories from a
request handler's loop fails at runtime with

    cannot perform operation: another operation is in progress

This rule exists because that shipped. The ingest-key directory awaited
``bridge.ingest_keys.tenant_for_hash(...)`` directly, reasoning that going through
the portal would serialise ingest. Every unit test passed — the unit suite runs on
SQLite, which has no loop affinity — and every real request against Postgres came
back ``401 ingest key directory unavailable``, which reads exactly like a bad key.

Tests could not hold this line. A ``TestClient`` serves one request at a time, so
the connection is never contended and the mismatch never surfaces; a guardrail
written as an integration test passed with the bug reintroduced. The property is
structural, so the guardrail is structural: every one of these repositories is
reached through ``portal.call``, never awaited directly.
"""

from __future__ import annotations

import ast

from tests.conformance.astutil import package_src
from tests.conformance.rulebase import Rule, RuleKind


def _portal_bound_attributes() -> frozenset[str]:
    """Every StoreBridge property that hands back a RAW async repository.

    DERIVED from the bridge, not listed here. A hand-maintained set is a guardrail that
    silently narrows: adding `connections` to the bridge without also remembering to add
    it here reintroduced the exact bug this rule documents, and the rule stayed green
    while doing so. Anything whose return annotation is a `Pg…` repository is on the
    portal's loop; the `Sync…` facades call through the portal themselves and are safe.
    """
    source = (package_src("server", app=True) / "store_bridge.py").read_text()
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.FunctionDef):
            continue
        returns = node.returns
        if isinstance(returns, ast.Name) and returns.id.startswith("Pg"):
            found.add(node.name)
    return frozenset(found)


_PORTAL_BOUND: frozenset[str] = _portal_bound_attributes()


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    for node in ast.walk(ast.parse(subject)):
        if not isinstance(node, ast.Await):
            continue
        call = node.value
        if not isinstance(call, ast.Call):
            continue
        method = call.func
        # `await <anything>.<repo>.<method>(...)`
        if (
            isinstance(method, ast.Attribute)
            and isinstance(method.value, ast.Attribute)
            and method.value.attr in _PORTAL_BOUND
        ):
            return True
    return False


def _negative_fixture() -> object:
    return (
        "async def tenant_for(self, key):\n"
        "    bridge = self._require()\n"
        "    return await bridge.ingest_keys.tenant_for_hash(key)\n"
    )


def _foundation_subject() -> object:
    return (package_src("server", app=True) / "credentials.py").read_text()


RULE = Rule(
    name="portal_bound_repository_access",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="SERVER",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
