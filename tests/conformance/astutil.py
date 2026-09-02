"""Small AST/import helpers shared by the static conformance rules."""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGES_DIR = REPO_ROOT / "packages"
APPS_DIR = REPO_ROOT / "apps"


def package_src(pkg: str, *, app: bool = False) -> Path:
    """The src namespace dir for a package, e.g. valuemaxx/core.

    ``app=True`` looks under ``apps/`` instead of ``packages/`` — the surfaces and
    the runnable assembly live there and are equally subject to conformance rules.
    """
    root = APPS_DIR if app else PACKAGES_DIR
    return root / pkg / "src" / "valuemaxx" / pkg


# core, domain and capabilities are type homes and the capability spine, not logic, so
# a rule about logic never scans them. `domain` joined when core split into the
# published CONTRACT (core) and the backend's own model (domain).
_NOT_LOGIC = frozenset({"core", "domain", "capabilities"})


def logic_packages() -> tuple[str, ...]:
    """The logic packages PRESENT IN THIS TREE, discovered rather than listed.

    Written for the open-source split: `capture` and `core` become installed
    dependencies of the private repo and workspace members of the public one, so a
    hardcoded tuple is wrong in one repo whichever way it is written. Discovery
    makes the same rule file correct in both — each repo scans exactly what it
    holds, and no package is left covered by neither.
    """
    if not PACKAGES_DIR.is_dir():
        return ()
    return tuple(
        sorted(
            d.name
            for d in PACKAGES_DIR.iterdir()
            if d.is_dir()
            and d.name not in _NOT_LOGIC
            and (d / "src" / "valuemaxx" / d.name).is_dir()
        )
    )


def imported_roots(source: str) -> set[str]:
    """The set of top-level import roots in a Python source string."""
    tree = ast.parse(source)
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def defines_pydantic_model(source: str) -> bool:
    """True if the source declares a class that looks like a pydantic model."""
    tree = ast.parse(source)
    model_bases = {"BaseModel", "StrictModel", "TenantScopedModel"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            base_names = {b.id for b in node.bases if isinstance(b, ast.Name)}
            base_names |= {b.attr for b in node.bases if isinstance(b, ast.Attribute)}
            if base_names & model_bases:
                return True
    return False


__all__ = [
    "PACKAGES_DIR",
    "REPO_ROOT",
    "defines_pydantic_model",
    "imported_roots",
    "package_src",
]


def first_present_package(*candidates: str) -> str:
    """The first named package that EXISTS IN THIS TREE.

    Companion to :func:`logic_packages`, for the same reason: a rule's foundation
    subject has to be a file the repo actually holds, and the open-source split means
    the two repos hold different ones. Naming an ordered list lets one rule file resolve
    correctly in both instead of pinning a path that is missing on one side.
    """
    for candidate in candidates:
        if package_src(candidate).is_dir():
            return candidate
    raise LookupError(f"none of {candidates} is present in this tree")
