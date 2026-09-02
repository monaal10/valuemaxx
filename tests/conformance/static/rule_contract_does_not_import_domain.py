"""contract_does_not_import_domain — the published half never reaches the private one.

``valuemaxx.core`` is the CONTRACT: the vocabulary a producer and a consumer must agree
on, with four implementers (both SDKs, the gateway, the backend). It is published.
``valuemaxx.domain`` is the backend's own model — repositories for backend types, the
binding cascade's results, optimization state, allocation, reconciliation, rollup — with
one implementer, and it is never published.

The dependency runs ONE WAY. A single import of ``valuemaxx.domain`` from ``core`` puts
the backend's model back inside the published wheel, because the wheel ships core's
import closure. Before the split this could not be stated at all: both halves lived in
one package, so "core must not import the backend model" had no subject.

That is why the split is a TIGHTENING rather than a loosening under AGENTS.md §5a — it
adds a constraint, and ``no_type_outside_core`` still holds over both type homes.

``flags_violation`` flags a source that imports ``valuemaxx.domain``. The negative
fixture is core reaching for a repository that persists a backend type; the foundation
subject is every module core actually ships.
"""

from __future__ import annotations

import ast

from tests.conformance.astutil import package_src
from tests.conformance.rulebase import Rule, RuleKind

_FORBIDDEN_ROOT = "valuemaxx.domain"


def _imports_domain(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        modules: list[str] = []
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.append(node.module)
        elif isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        for module in modules:
            if module == _FORBIDDEN_ROOT or module.startswith(f"{_FORBIDDEN_ROOT}."):
                return True
    return False


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return _imports_domain(subject)


def _negative_fixture() -> object:
    return "from valuemaxx.domain.repositories import OutcomeEventRepository\n"


def _foundation_subject() -> object:
    """Every module `core` ships, concatenated — the exact thing the wheel carries."""
    return "\n".join(py.read_text() for py in sorted(package_src("core").rglob("*.py")))


def contract_modules_importing_domain() -> list[str]:
    """Scan core; return every module that reaches into the backend's model."""
    return [
        py.name
        for py in sorted(package_src("core").rglob("*.py"))
        if _imports_domain(py.read_text())
    ]


RULE = Rule(
    name="contract_does_not_import_domain",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="foundation",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
