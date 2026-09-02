"""Assemble the open-source gateway repo from this workspace.

The split (``docs/plans/2026-09-02-open-source-split-design.md``) publishes the capture
path — gateway, capture, core, capabilities, the TypeScript SDK — and keeps the binding
cascade, eval, optimization and every surface closed. This script mirrors that subset
into a standalone repo so the public tree is *derived*, never hand-maintained: a change
to ``packages/capture`` is re-synced by running this again, not by remembering to copy.

Two things it does beyond copying, both because a repo is not a subdirectory:

* It writes a public ``pyproject.toml`` whose uv workspace lists only the four public
  members. The private root lists ``packages/*``, which would resolve to nothing there.
* It brings the conformance harness and the seven rules that read public source. Three
  guard only public code; four guard both sides and exist in both repos, because a rule
  that stops seeing its subject keeps passing, and a guardrail that silently narrows is
  worse than one that breaks.

``sdks/python`` is included as of 2026-09-02. It was absent while ``_bootstrap.py``
imported ``valuemaxx.outcomes.instrument`` at runtime — a private package — which would
have made the public tree fail to stand alone. That code now lives in
``valuemaxx.capture.instrument`` and ``valuemaxx.core.wire``, all public, so the SDK
joins the mirror. It belongs here more than anything else does: it executes inside the
customer's own process, which is the strongest case for being readable.

    python scripts/assemble_public_repo.py --out ../valuemaxx-gateway
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]

# Directories mirrored whole, source -> destination (identical paths today; the pair
# keeps a future re-layout of the public repo from becoming a rename-by-hand).
_TREES: tuple[tuple[str, str], ...] = (
    ("packages/core", "packages/core"),
    ("packages/capabilities", "packages/capabilities"),
    ("packages/capture", "packages/capture"),
    ("apps/gateway", "apps/gateway"),
    ("sdks/typescript", "sdks/typescript"),
    ("sdks/python", "sdks/python"),
    ("fly/gateway", "fly/gateway"),
)

_FILES: tuple[tuple[str, str], ...] = (
    # NOT the root LICENSE — that one is all-rights-reserved and correct for the
    # private repo. Shipping it here would publish a "readable, auditable, self-hostable
    # gateway" under a licence granting nobody the right to read, audit or host it,
    # which is the whole point of this repo. Apache 2.0, taken from the SDK that already
    # carries it so there is one copy of the text.
    ("sdks/typescript/LICENSE", "LICENSE"),
    ("tests/conformance/__init__.py", "tests/conformance/__init__.py"),
    ("tests/conformance/astutil.py", "tests/conformance/astutil.py"),
    ("tests/conformance/rulebase.py", "tests/conformance/rulebase.py"),
    ("tests/conformance/static/__init__.py", "tests/conformance/static/__init__.py"),
    # Cross-language wire fixtures. Named one by one rather than copying the directory:
    # its onboarding and baggage generators import private packages, and its
    # test_baggage_parity.py imports the root `tests` package, which does not exist here.
    ("tests/wire_contract/__init__.py", "tests/wire_contract/__init__.py"),
    ("tests/wire_contract/semconv_keys.json", "tests/wire_contract/semconv_keys.json"),
    ("tests/wire_contract/run_id_wire.json", "tests/wire_contract/run_id_wire.json"),
    (
        "tests/wire_contract/generate_semconv_fixture.py",
        "tests/wire_contract/generate_semconv_fixture.py",
    ),
    (
        "tests/wire_contract/generate_run_id_wire_fixture.py",
        "tests/wire_contract/generate_run_id_wire_fixture.py",
    ),
    # Consumed by sdks/typescript/test/baggage-parity.test.ts. Its generator imports
    # valuemaxx.outcomes and stays private, so this fixture cannot be regenerated in the
    # public repo until `instrument` moves into `capture` — see the plan.
    (
        "tests/wire_contract/baggage_parity_golden.json",
        "tests/wire_contract/baggage_parity_golden.json",
    ),
)

# The rules that read public source out of the tree. After the split a rule scanning
# `packages/capture/**` finds site-packages in the private repo, so the public repo
# runs these over its own tree. The four marked `both` also stay private, retargeted
# onto a private subject.
_RULES: tuple[str, ...] = (
    "rule_streaming_no_delta_sum",  # public only
    "rule_granularity_labeled",  # public only
    "rule_gateway_telemetry_contract",  # public only
    "rule_no_tiktoken_for_cost",  # both
    "rule_no_type_outside_core",  # both
    "rule_dependency_direction",  # both
    "rule_replay_workload_scoped",  # both
)

_IGNORE = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    ".pytest_cache",
    "node_modules",
    "dist",
    "build",
    "*.egg-info",
    ".venv",
    ".ruff_cache",
)

_PYPROJECT = """\
[project]
name = "valuemaxx-gateway-workspace"
version = "0.0.0"
description = "The valuemaxx capture gateway — an observe-only reverse proxy for LLM traffic"
requires-python = ">=3.11"
license = "Apache-2.0"
readme = "README.md"

[tool.uv.workspace]
members = [
    "packages/core",
    "packages/capabilities",
    "packages/capture",
    "apps/gateway",
    "sdks/python",
]

[tool.uv]
package = false

[dependency-groups]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
    "pytest-asyncio>=0.24",
    "hypothesis>=6.100",
    "ruff>=0.6",
    "pyright>=1.1.380",
    # The gateway's own tests drive it through fastapi's TestClient. In the private
    # workspace fastapi arrives transitively from a surface package; here nothing else
    # pulls it, and without it every gateway test fails at collection.
    "fastapi>=0.110",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["packages", "apps", "sdks/python", "tests"]
addopts = "--strict-markers --strict-config --import-mode=importlib"
consider_namespace_packages = true
markers = [
    "conformance: a conformance rule test (institutional memory; blocks merge)",
    "behavioral: a runtime, sentinel-driven conformance rule (needs runtime fixtures)",
    "static: a static AST / import-graph conformance rule (no runtime needed)",
]
filterwarnings = [
    "ignore:Using `httpx` with `starlette.testclient`",
]
"""

_README = """\
# valuemaxx gateway

An observe-only reverse proxy for LLM traffic. It forwards your request to the provider
unchanged, and on the way back it reads the usage the provider reported and prices it.

It is published because of the obvious objection to putting a proxy in front of
production traffic holding your provider key. You can read exactly what happens to that
key, and you can run this yourself.

## What it does

* Forwards to OpenAI, Anthropic and compatible providers, streaming included.
* Reads token counts from the provider's own response — never estimated, never
  re-tokenized locally. A call whose usage the provider did not report is labeled as
  such rather than guessed at.
* Reports each call as an OTLP span to a backend you point it at.
* Ships the versioned price book (`packages/capture/.../pricing.py`) that turns those
  token counts into money. The gateway itself does not price: it stamps a cost only when
  the provider states an authoritative billed one, and labels that `provider_reconciled`
  so an estimate and a reconciled figure are never confused downstream.

It does not decide anything, does not modify requests, and fails open: if telemetry
cannot be written, your call still goes through. The one exception is a request that
explicitly addresses an experiment arm, and it is off unless you turn it on
(`VALUEMAXX_GATEWAY_ENFORCEMENT_ENABLED`).

## Run it

    docker compose up

Or see `fly/gateway/Dockerfile` for a single-container deploy. Configuration is
environment variables only; `apps/gateway/src/valuemaxx/gateway/config.py` is the
complete list.

## Layout

| Path | What |
|---|---|
| `apps/gateway` | the proxy itself |
| `packages/capture` | token parsing, streaming usage recovery, the price book, OTLP ingest |
| `packages/core` | the typed spine — domain types, enums, repository interfaces |
| `packages/capabilities` | the capability registry |
| `sdks/typescript` | the producer SDK |

## Tests

    uv sync --all-packages && uv run pytest

`--all-packages` is required: the workspace root is a virtual project, so a plain
`uv sync` installs its dev tools without installing the members, and every test then
fails at collection with `No module named 'valuemaxx'`.

`tests/conformance/` holds static rules that fail the build when an invariant is
violated — a streaming response summed from deltas instead of the provider's terminal
usage, a cost derived from local tokenization, a domain type defined outside `core`.
They are here rather than in a style guide because each one is a bug that happened.

## This repo is generated

The source of truth is a private monorepo. `scripts/assemble_public_repo.py` mirrors the
capture path out of it, and a release pushes the result here — one commit per release,
so `git blame` works at release granularity.

That has a consequence worth knowing before you spend time: **a pull request here cannot
be merged as-is.** It would be overwritten by the next release. Open an issue, or send
the PR anyway and we will apply it upstream and credit you — it will appear here on the
next release rather than as your commit. If that trade is not worth it to you, that is a
fair call, and saying so is more useful than a stale fork.

Issues and security reports are the fastest path either way.

## Licence

Apache 2.0.
"""

_GITIGNORE = """\
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/
node_modules/
dist/
coverage/
*.tsbuildinfo
"""

_LOADER = '''"""Discover every conformance ``rule_*.py`` module and expose its ``RULE``.

Static only. The behavioral rules are runtime, sentinel-driven checks over the backend,
and the backend is not in this repo.
"""

from __future__ import annotations

import importlib
import pkgutil
from typing import TYPE_CHECKING

import tests.conformance.static as static_pkg

if TYPE_CHECKING:
    from tests.conformance.rulebase import Rule


def all_rules() -> list[Rule]:
    """Every declared conformance rule, sorted by name."""
    rules: list[Rule] = []
    for info in pkgutil.iter_modules(static_pkg.__path__):
        if not info.name.startswith("rule_"):
            continue
        module = importlib.import_module(f"{static_pkg.__name__}.{info.name}")
        rule = getattr(module, "RULE", None)
        if rule is not None:
            rules.append(rule)
    return sorted(rules, key=lambda r: r.name)


__all__ = ["all_rules"]
'''

_TEST_META = '''"""The conformance meta-suite — wires every rule module into pytest collection.

Each rule carries a synthetic violation it must flag and a real subject it must accept.
Asserting both is what makes a rule meaningful rather than an empty function that always
returns False.

The rules here are the ones that read this repo's own source. Four of them
(``no_tiktoken_for_cost``, ``no_type_outside_core``, ``dependency_direction``,
``replay_workload_scoped``) also exist in the backend repo, scoped to its tree. Two
copies is the price of two repos: a rule that stops seeing its subject keeps passing,
and a guardrail that silently narrows is worse than one that breaks.
"""

from __future__ import annotations

import pytest

from tests.conformance.loader import all_rules
from tests.conformance.rulebase import Rule, RuleKind

_RULES = all_rules()
_IDS = [r.name for r in _RULES]

# Exact, not a minimum. The count is what stops a rule being quietly deleted.
_EXPECTED = {
    "streaming_no_delta_sum",
    "granularity_labeled",
    "gateway_telemetry_contract",
    "no_tiktoken_for_cost",
    "no_type_outside_core",
    "dependency_direction",
    "replay_workload_scoped",
}


def test_rules_were_discovered() -> None:
    """test_rules_were_discovered: the harness is wired, not silently empty."""
    assert {r.name for r in _RULES} == _EXPECTED


@pytest.mark.conformance
@pytest.mark.parametrize("rule", _RULES, ids=_IDS)
def test_each_rule_flags_its_negative_fixture(rule: Rule) -> None:
    """test_each_rule_flags_its_negative_fixture: every rule flags its synthetic violation."""
    assert rule.flags_violation(rule.negative_fixture()) is True, (
        f"rule {rule.name!r} did not flag its own negative fixture"
    )


@pytest.mark.conformance
@pytest.mark.parametrize("rule", _RULES, ids=_IDS)
def test_each_rule_accepts_this_tree(rule: Rule) -> None:
    """test_each_rule_accepts_this_tree: every rule passes against the real source."""
    assert rule.green_now, f"rule {rule.name!r} is not green; nothing here owns turning it green"
    assert rule.foundation_subject is not None
    assert rule.flags_violation(rule.foundation_subject()) is False, (
        f"rule {rule.name!r} wrongly flags this repo's own source"
    )


def test_every_rule_is_static() -> None:
    """test_every_rule_is_static: behavioral rules need the backend and are not here."""
    for rule in _RULES:
        assert rule.kind is RuleKind.STATIC


def test_substantive_scans_pass_over_this_tree() -> None:
    """test_substantive_scans_pass_over_this_tree: the scans run, and find nothing.

    ``no_tiktoken_for_cost`` walks the packages directory. In a repo that does not hold
    ``capture`` that walk finds nothing AND still passes, which is why this repo runs
    its own copy — the assertion is only worth something where the subject is present.
    """
    from tests.conformance.static import (
        rule_dependency_direction,
        rule_no_tiktoken_for_cost,
        rule_no_type_outside_core,
    )

    assert rule_no_type_outside_core.foundation_has_no_stray_domain_models() == []
    assert rule_dependency_direction.foundation_logic_cross_imports() == {}
    assert rule_no_tiktoken_for_cost.foundation_tiktoken_imports() == []
'''

_COMPOSE = """\
# The capture gateway, standalone — `docker compose up`.
#
# It forwards to the provider and reports what each call cost. Point your client's base
# URL at http://localhost:8080 and keep using your provider key as you already do.
#
#   docker compose up --build
#
# VALUEMAXX_GATEWAY_BACKEND is where usage reports are sent, and it is REQUIRED: a
# gateway with nowhere to report passes every health check while dropping every span,
# and you find out weeks later from an empty dashboard. It refuses to start instead.

services:
  gateway:
    build:
      context: .
      dockerfile: fly/gateway/Dockerfile
    ports:
      - "8080:8080"
    environment:
      VALUEMAXX_GATEWAY_HOST: "0.0.0.0"
      VALUEMAXX_GATEWAY_PORT: "8080"
      VALUEMAXX_GATEWAY_BACKEND: "http://your-backend:8000"
"""


def assemble(out: Path) -> None:
    """Mirror the public subset into ``out``, replacing whatever is already there."""
    for source_name, destination_name in _TREES:
        source = _ROOT / source_name
        if not source.is_dir():
            raise SystemExit(f"error: missing source tree {source_name}")
        destination = out / destination_name
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(source, destination, ignore=_IGNORE)

    for source_name, destination_name in _FILES:
        source = _ROOT / source_name
        if not source.is_file():
            raise SystemExit(f"error: missing source file {source_name}")
        destination = out / destination_name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    rules_out = out / "tests" / "conformance" / "static"
    rules_out.mkdir(parents=True, exist_ok=True)
    for rule in _RULES:
        shutil.copy2(_ROOT / "tests" / "conformance" / "static" / f"{rule}.py", rules_out)

    (out / "tests" / "conformance" / "loader.py").write_text(_LOADER)
    (out / "tests" / "conformance" / "test_meta.py").write_text(_TEST_META)
    (out / "tests" / "__init__.py").write_text("")
    (out / "pyproject.toml").write_text(_PYPROJECT)
    # The private root compose builds the BACKEND from `.`; neither the backend nor its
    # Dockerfile is here. The public repo stands up the gateway alone, which is the
    # whole self-host claim.
    (out / "docker-compose.yml").write_text(_COMPOSE)
    (out / "README.md").write_text(_README)
    # Generated, not copied. The mirror job rsyncs with --delete, so a file the
    # assembler does not produce is removed from the public repo on every release —
    # a hand-written .gitignore would vanish on the first one.
    (out / ".gitignore").write_text(_GITIGNORE)

    # fly/gateway/Dockerfile builds with `uv sync --frozen`, which refuses to run
    # without a lock. Resolving it here rather than by hand keeps it in step with the
    # four pyprojects that were just copied.
    subprocess.run(["uv", "lock"], cwd=out, check=True, capture_output=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="the public repo's root")
    arguments = parser.parse_args(argv)
    out = arguments.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    assemble(out)
    print(f"assembled the public tree into {out}")
    return 0


if __name__ == "__main__":  # pragma: no cover - process entrypoint
    sys.exit(main())
