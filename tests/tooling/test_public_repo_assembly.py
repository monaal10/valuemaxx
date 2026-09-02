"""The public tree the split publishes is assembled by script, and imports nothing private.

``scripts/assemble_public_repo.py`` mirrors the open-source subset of this workspace
(``docs/plans/2026-09-02-open-source-split-design.md``) into a standalone repo. It runs
again on every change to the gateway path, so the guarantee that matters is not "it
copied files" but **the assembled tree cannot import a package that stays closed**.

That is a real failure, already caught once: ``sdks/python`` was on the plan's public
list while ``_bootstrap.py`` imported ``valuemaxx.outcomes.instrument`` at runtime.
Nothing else would have noticed until the published package failed to import. That
import moved to ``valuemaxx.capture.instrument`` on 2026-09-02 and the SDK now ships.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _ROOT / "scripts" / "assemble_public_repo.py"

# Every valuemaxx package that stays closed. An import of one of these from the
# assembled tree is the failure this file exists to catch.
_PRIVATE = frozenset(
    {
        "attribution",
        "optimization",
        "eval",
        "reconciliation",
        "metrics",
        "allocation",
        "outcomes",
        "onboarding",
        "store",
        "auth",
        "server",
        "api",
        "mcp",
        "cli",
        "notify",
        "eval_runner",
        "agent_integrability",
    }
)


def _assemble(destination: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(_SCRIPT), "--out", str(destination)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def _imported_valuemaxx_modules(source: Path) -> set[str]:
    """Second dotted segment of every ``valuemaxx.*`` import, from real imports only."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            parts = node.module.split(".")
            if parts[0] == "valuemaxx" and len(parts) > 1:
                found.add(parts[1])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "valuemaxx" and len(parts) > 1:
                    found.add(parts[1])
    return found


def test_assembled_tree_imports_no_private_package(tmp_path: Path) -> None:
    """test_assembled_tree_imports_no_private_package: the public tree stands alone."""
    out = tmp_path / "public"
    _assemble(out)

    offenders: dict[str, set[str]] = {}
    for source in out.rglob("*.py"):
        leaked = _imported_valuemaxx_modules(source) & _PRIVATE
        if leaked:
            offenders[str(source.relative_to(out))] = leaked

    assert offenders == {}, f"public tree imports private packages: {offenders}"


def test_assembled_tree_carries_the_planned_paths(tmp_path: Path) -> None:
    """test_assembled_tree_carries_the_planned_paths: every path the plan names is present."""
    out = tmp_path / "public"
    _assemble(out)

    for expected in (
        "packages/core/src/valuemaxx/core/wire.py",
        "packages/capture/src/valuemaxx/capture/pricing.py",
        "packages/capabilities/src/valuemaxx/capabilities/registry.py",
        "apps/gateway/src/valuemaxx/gateway/app.py",
        "sdks/typescript/package.json",
        "fly/gateway/Dockerfile",
        "tests/wire_contract/semconv_keys.json",
        "docker-compose.yml",
        "uv.lock",
        "LICENSE",
        "README.md",
        "pyproject.toml",
    ):
        assert (out / expected).is_file(), f"missing from the assembled tree: {expected}"


def test_python_sdk_ships(tmp_path: Path) -> None:
    """test_python_sdk_ships: sdks/python is public, and its private import is gone.

    Replaces ``test_python_sdk_is_held_back``, which asserted the opposite while
    ``_bootstrap.py`` imported ``valuemaxx.outcomes.instrument``. That code moved to
    ``valuemaxx.capture.instrument``/``valuemaxx.core.wire``, so the hold-back is wrong
    and this is the inverse guardrail: the SDK runs inside the customer's own process,
    which is the strongest reason anything here has to be readable.
    """
    out = tmp_path / "public"
    _assemble(out)

    assert (out / "sdks" / "python" / "src" / "valuemaxx" / "sdk" / "__init__.py").is_file()
    assert (out / "sdks" / "python" / "pyproject.toml").is_file()


def test_conformance_rules_guarding_public_code_come_along(tmp_path: Path) -> None:
    """test_conformance_rules_guarding_public_code_come_along: the guardrails ship too.

    A rule reading ``packages/capture`` stops seeing anything once capture is a
    dependency rather than a directory. Silently passing is worse than failing, so the
    public repo runs its own copy over its own tree.
    """
    out = tmp_path / "public"
    _assemble(out)
    rules = out / "tests" / "conformance" / "static"
    for rule in (
        "rule_streaming_no_delta_sum.py",
        "rule_granularity_labeled.py",
        "rule_gateway_telemetry_contract.py",
        "rule_no_tiktoken_for_cost.py",
        "rule_no_type_outside_core.py",
        "rule_dependency_direction.py",
        "rule_replay_workload_scoped.py",
    ):
        assert (rules / rule).is_file(), f"public repo lost its copy of {rule}"


def test_assembly_is_idempotent(tmp_path: Path) -> None:
    """test_assembly_is_idempotent: re-running over an existing tree is safe and stable."""
    out = tmp_path / "public"
    _assemble(out)
    first = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    _assemble(out)
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == first


def test_no_proprietary_licence_survives_into_the_public_tree(tmp_path: Path) -> None:
    """test_no_proprietary_licence_survives_into_the_public_tree: it ships Apache 2.0.

    The four public packages were written as private workspace members, so they carried
    ``LicenseRef-Proprietary`` and the ``Private :: Do Not Upload`` classifier. Either
    one reaching the public repo is a licence contradiction in the published artifact —
    npm was already being told two different things about the TypeScript SDK.
    """
    out = tmp_path / "public"
    _assemble(out)

    offenders = [
        f"{path.relative_to(out)}:{number}"
        for path in (*out.rglob("*.toml"), *out.rglob("*.json"))
        if "node_modules" not in path.parts
        for number, line in enumerate(path.read_text().splitlines(), start=1)
        if "LicenseRef-Proprietary" in line or "Do Not Upload" in line or "UNLICENSED" in line
    ]
    assert offenders == [], f"proprietary licence markers in the public tree: {offenders}"


def test_public_conformance_rules_are_actually_run(tmp_path: Path) -> None:
    """test_public_conformance_rules_are_actually_run: the copies are wired into pytest.

    Copying rule modules is not enough. The private harness discovers them through
    ``loader.py``, which imports a ``behavioral`` package the public repo does not have,
    and ``test_meta.py`` asserts a rule count of 42. Without its own runner the public
    repo would ship seven guardrails that no build ever executes — which looks exactly
    like having them.
    """
    out = tmp_path / "public"
    _assemble(out)
    conformance = out / "tests" / "conformance"
    assert (conformance / "test_meta.py").is_file()

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/conformance",
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
        ],
        cwd=out,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-4000:]
    assert "no tests ran" not in result.stdout, "the public conformance suite collected nothing"


def test_compose_builds_the_gateway_not_the_backend(tmp_path: Path) -> None:
    """test_compose_builds_the_gateway_not_the_backend: self-host means the gateway.

    The private root compose builds the backend from `.`. Copied verbatim into a repo
    holding neither the backend nor its Dockerfile, `docker compose up` fails on the
    first line — which is the one command the README tells a sceptical reader to run.
    """
    out = tmp_path / "public"
    _assemble(out)
    compose = (out / "docker-compose.yml").read_text()
    assert "fly/gateway/Dockerfile" in compose
    assert "postgres" not in compose
    assert "valuemaxx-backend" not in compose


def test_the_public_tree_ships_a_permissive_licence(tmp_path: Path) -> None:
    """test_the_public_tree_ships_a_permissive_licence: not the all-rights-reserved one.

    The assembler used to map the root ``LICENSE`` straight across, so the public repo
    would have shipped "Copyright (c) 2026 valuemaxx. All rights reserved." A gateway
    published as readable, auditable and self-hostable, under a licence granting nobody
    the right to read, audit or host it, is worse than not publishing it: it reads as a
    mistake or as bad faith, and it is the one file every cautious reader opens first.

    The private repo's LICENSE stays proprietary; only the assembled tree is permissive.
    """
    out = tmp_path / "public"
    _assemble(out)
    licence = (out / "LICENSE").read_text()

    assert "Apache License" in licence, "the public tree must ship a permissive licence"
    assert "All rights reserved" not in licence, (
        "the public tree is shipping the private repo's all-rights-reserved LICENSE"
    )
    assert "All rights reserved" in (_ROOT / "LICENSE").read_text(), (
        "the PRIVATE repo's LICENSE must stay proprietary"
    )


def test_the_public_tree_tests_every_member_it_declares(tmp_path: Path) -> None:
    """test_the_public_tree_tests_every_member_it_declares: no member ships untested.

    `sdks/python` was added to the workspace members without being added to
    `testpaths`, so its tests existed in the published repo and never ran. A member
    whose tests are silently skipped is worse than one that is absent: the repo looks
    covered and is not.
    """
    out = tmp_path / "public"
    _assemble(out)
    pyproject = (out / "pyproject.toml").read_text()

    members = re.findall(
        r'^\s*"([^"]+)",\s*$', pyproject.partition("[tool.uv.workspace]")[2].partition("]")[0], re.M
    )
    testpaths = re.search(r"testpaths = \[([^\]]*)\]", pyproject)
    assert testpaths is not None
    covered = re.findall(r'"([^"]+)"', testpaths.group(1))

    for member in members:
        assert any(member == c or member.startswith(f"{c}/") for c in covered), (
            f"workspace member {member!r} is not covered by testpaths {covered}"
        )


def test_the_readme_run_command_installs_the_members(tmp_path: Path) -> None:
    """test_the_readme_run_command_installs_the_members: the quickstart must work.

    The README said `uv sync && uv run pytest`, which fails at collection with 68
    errors because a virtual workspace root does not install its members without
    `--all-packages`. The first thing anyone does with an open-source repo is clone it
    and run the tests; a quickstart that fails immediately costs exactly the credibility
    this repo exists to earn.
    """
    out = tmp_path / "public"
    _assemble(out)
    readme = (out / "README.md").read_text()

    assert "uv sync --all-packages" in readme
    assert "uv sync && uv run pytest" not in readme


def test_the_assembler_produces_every_file_the_mirror_keeps(tmp_path: Path) -> None:
    """test_the_assembler_produces_every_file_the_mirror_keeps: nothing hand-written survives.

    The release job syncs with ``rsync --delete``, so any file the assembler does not
    generate is deleted from the public repo on the next release. ``.gitignore`` was
    written by hand when the repo was first staged and would have disappeared on the
    first release, silently committing ``.venv`` and ``node_modules`` thereafter.
    """
    out = tmp_path / "public"
    _assemble(out)

    assert (out / ".gitignore").is_file(), "the assembler must generate .gitignore"
    ignored = (out / ".gitignore").read_text()
    for pattern in (".venv/", "node_modules/", "__pycache__/", "dist/"):
        assert pattern in ignored, f"{pattern} must be ignored in the public repo"
