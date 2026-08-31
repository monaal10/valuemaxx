"""Find the eval suites a customer already has, without asking them a question.

Nobody is asked "do you have evals?" as free text. The repo already answers it: a
promptfoo config, a `deepeval` import, a package script named `eval`. This walks the
tree read-only and reports what it saw.

Discovery PROPOSES and never concludes, exactly as ``discover.py`` ships every cluster
``confirmed=False``. The onboarding agent turns a candidate into a question a human
answers — *"you have promptfoo suites under `src/workflows/*/prompts/`, run with
`bun run eval` — use them as an experiment substrate?"* A guessed eval command that
silently runs the wrong thing is worse than asking.

Two things it deliberately does not do:

* **It does not invent a command.** When no script can be derived, ``command`` is
  ``None`` rather than a plausible ``npx promptfoo eval``. A customer's wrapper usually
  does real work first — generating prompt artefacts, selecting suites — and bypassing
  it would run something other than their eval.
* **It does not search vendored trees.** A dependency's own promptfoo fixtures are not
  the customer's eval suite.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final, cast

from valuemaxx.onboarding import rules
from valuemaxx.onboarding.capabilities import EvalHarness, EvalSuiteCandidate

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence
    from pathlib import Path

# Filenames that identify a promptfoo suite. `promptfoo.eval.yaml` is the per-prompt
# convention (vibechk uses it); `promptfooconfig.*` is promptfoo's own default.
_PROMPTFOO_NAMES: Final[frozenset[str]] = frozenset(
    {
        "promptfoo.eval.yaml",
        "promptfoo.eval.yml",
        "promptfooconfig.yaml",
        "promptfooconfig.yml",
        "promptfooconfig.json",
    }
)

# An import that identifies a harness in source. Checked as a substring of the file's
# text: an AST parse would be stricter, but these appear in TS and Python alike and the
# result is a proposal a human confirms, not a binding decision.
_IMPORT_MARKERS: Final[tuple[tuple[str, EvalHarness], ...]] = (
    ("deepeval", "deepeval"),
    ("ragas", "ragas"),
    ("braintrust", "braintrust"),
    ("langsmith", "langsmith"),
)

# Lockfile to the package manager that owns it. The customer's own runner, not ours.
_LOCKFILES: Final[tuple[tuple[str, str], ...]] = (
    ("bun.lock", "bun"),
    ("bun.lockb", "bun"),
    ("pnpm-lock.yaml", "pnpm"),
    ("yarn.lock", "yarn"),
    ("package-lock.json", "npm"),
)

_SOURCE_SUFFIXES: Final[tuple[str, ...]] = (".py", ".ts", ".tsx", ".js", ".mjs")

# A promptfoo provider id starts with its vendor: `anthropic:messages:claude-opus-4-6`,
# `openai:gpt-5`. That prefix is the gateway route the suite's calls must be sent
# through, and the env var the runner sets to send them there.
_PROVIDER_ENV: Final[Mapping[str, str]] = {
    "anthropic": "ANTHROPIC_BASE_URL",
    "openai": "OPENAI_BASE_URL",
    "deepseek": "DEEPSEEK_BASE_URL",
    "openrouter": "OPENROUTER_BASE_URL",
    "gemini": "GOOGLE_GEMINI_BASE_URL",
    "google": "GOOGLE_GEMINI_BASE_URL",
}

# Gateway route names, which are not always the vendor prefix promptfoo uses.
_ROUTE: Final[Mapping[str, str]] = {"google": "gemini"}


def providers_in(config_text: str) -> tuple[str, ...]:
    """Return the gateway routes a promptfoo config's providers resolve to.

    Read textually rather than by parsing YAML: a config may template its provider id
    (`{{env.MODEL}}`), and a vendor prefix we can see is worth proposing while one we
    cannot is worth leaving to the human. Discovery proposes; it never concludes.
    """
    found: list[str] = []
    for line in config_text.splitlines():
        stripped = line.strip().removeprefix("- ").removeprefix("id:").strip().strip("\"'")
        vendor = stripped.split(":", 1)[0].strip().lower()
        if vendor in _PROVIDER_ENV and vendor not in found:
            found.append(vendor)
    return tuple(_ROUTE.get(vendor, vendor) for vendor in found)


def base_url_envs_for(vendors: Sequence[str]) -> tuple[tuple[str, str], ...]:
    """Map gateway routes to the (env var, route) pairs a runner spec needs."""
    pairs: list[tuple[str, str]] = []
    for route in vendors:
        vendor = next((k for k, v in _ROUTE.items() if v == route), route)
        env = _PROVIDER_ENV.get(vendor)
        if env is not None and (env, route) not in pairs:
            pairs.append((env, route))
    return tuple(pairs)


def discover_eval_suites(root: Path) -> tuple[EvalSuiteCandidate, ...]:
    """Return the eval suites found under ``root``, each unconfirmed.

    Args:
        root: the repository root to walk. Never written to, never executed.

    Returns:
        One candidate per harness found, with its config files sorted for determinism.
    """
    command = _eval_command(root)
    candidates: list[EvalSuiteCandidate] = []

    promptfoo = sorted(
        _relative(root, path) for path in _walk(root) if path.name in _PROMPTFOO_NAMES
    )
    if promptfoo:
        candidates.append(
            EvalSuiteCandidate(
                harness="promptfoo",
                config_files=tuple(promptfoo),
                command=command,
                evidence=f"{len(promptfoo)} promptfoo config file(s)",
            )
        )

    for harness, files in _harness_imports(root).items():
        candidates.append(
            EvalSuiteCandidate(
                harness=harness,
                config_files=tuple(sorted(files)),
                command=command,
                evidence=f"imports `{harness}` in {len(files)} file(s)",
            )
        )
    return tuple(candidates)


def _harness_imports(root: Path) -> dict[EvalHarness, list[str]]:
    found: dict[EvalHarness, list[str]] = {}
    for path in _walk(root):
        if path.suffix not in _SOURCE_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for marker, harness in _IMPORT_MARKERS:
            if _imports(text, marker):
                found.setdefault(harness, []).append(_relative(root, path))
    return found


def _imports(text: str, marker: str) -> bool:
    """Whether ``text`` imports ``marker``, in either language's spelling.

    Covers Python's `import x` / `from x import ...` and JS/TS's `from "x"` /
    `require("x")`. A bare mention of the word is NOT enough — "our ragas notes" in a
    comment must not propose a suite.
    """
    return any(
        form in text
        for form in (
            f"import {marker}",
            f"from {marker} ",
            f"from {marker}.",
            f'from "{marker}"',
            f"from '{marker}'",
            f'require("{marker}")',
            f"require('{marker}')",
        )
    )


def _eval_command(root: Path) -> tuple[str, ...] | None:
    """Derive the customer's own eval command from package.json plus their lockfile."""
    manifest = root / "package.json"
    if not manifest.is_file():
        return None
    try:
        payload: object = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    scripts = cast("dict[str, object]", payload).get("scripts")
    if not isinstance(scripts, dict):
        return None
    script = _eval_script_name(sorted(str(key) for key in cast("dict[str, object]", scripts)))
    if script is None:
        return None
    return (_package_manager(root), "run", script)


def _eval_script_name(names: Sequence[str]) -> str | None:
    """Prefer an exact `eval` script; fall back to the first `eval:*` variant.

    Anything merely CONTAINING "eval" (`evaluate-migrations`, `reeval`) is not matched:
    running the wrong script spends the customer's money on something we did not mean.
    """
    if "eval" in names:
        return "eval"
    return next((name for name in names if name.startswith("eval:")), None)


def _package_manager(root: Path) -> str:
    for lockfile, manager in _LOCKFILES:
        if (root / lockfile).is_file():
            return manager
    return "npm"


def _walk(root: Path) -> Iterator[Path]:
    """Yield files under ``root``, PRUNING vendored and hidden trees as it goes.

    Pruning during the walk rather than filtering after it is the difference between
    seconds and minutes on a real repository: ``rglob`` descends into ``node_modules``
    and materialises every path there before anything is discarded. Mirrors
    :func:`~valuemaxx.onboarding.scan._iter_source_files`, which prunes for the same
    reason.
    """
    ignored = frozenset(rules.IGNORED_DIRS)
    stack: list[Path] = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir())
        except (PermissionError, OSError):
            continue
        for entry in entries:
            if entry.is_dir():
                if entry.name in ignored or entry.name.startswith("."):
                    continue
                stack.append(entry)
            elif entry.is_file():
                yield entry


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()
