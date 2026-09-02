"""Every workspace module reaches the published wheel, or is excluded on purpose.

The backend ships as ONE wheel that force-includes each workspace package's source.
A package missing from that list is not a broken build — it is a wheel that imports
fine on a developer's machine, where every package is installed editable, and dies
at startup in the container with ``ModuleNotFoundError``.

That is not hypothetical: ``valuemaxx.auth`` and ``valuemaxx.optimization`` were
both absent, and the app image built cleanly and then failed to boot. Nothing in
the test suite noticed, because the test suite runs against the workspace.

So the rule is: a new package is bundled, or it is listed here as a deliberate
exclusion with a reason. Silence is not an option.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType

_ROOT = Path(__file__).resolve().parents[2]
_BUNDLER = _ROOT / "scripts" / "bundle_for_release.py"


def _bundler() -> ModuleType:
    """Import the bundler by path so the two lists are read, never re-parsed."""
    spec = importlib.util.spec_from_file_location("_vmx_bundler", _BUNDLER)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: The capture path — the only modules that may reach a customer's machine.
SDK_ONLY: frozenset[str] = frozenset({"core", "capabilities", "capture"})

EXCLUDED: dict[str, str] = {
    # Its own deployable, its own image, its own lifecycle. The gateway is the only
    # component on a customer's request path and must be releasable without shipping
    # the backend — putting it in the backend wheel would couple exactly the two
    # things that need to stay independent.
    "gateway": "ships as its own image; must be deployable without the backend",
}


def _bundled(target: str = "backend") -> set[str]:
    entries = _bundler()._TARGETS[target]
    return {src.split("/")[3] for src, _ in entries}


def _workspace_packages() -> set[str]:
    found: set[str] = set()
    for base in ("packages", "apps"):
        for directory in (_ROOT / base).iterdir():
            namespace = directory / "src" / "valuemaxx"
            if not namespace.is_dir():
                continue
            if any(m.is_dir() and not m.name.startswith("__") for m in namespace.iterdir()):
                found.add(directory.name)
    return found


def test_every_workspace_package_is_bundled_or_explicitly_excluded() -> None:
    missing = _workspace_packages() - _bundled("backend") - set(EXCLUDED)

    assert not missing, (
        f"{sorted(missing)} are in the workspace but not in the release wheel. "
        "The image will build and then fail to import at startup. Add them to "
        "scripts/bundle_for_release.py, or to EXCLUDED here with the reason."
    )


def test_no_exclusion_outlives_the_package_it_names() -> None:
    """A stale exclusion silently re-permits a real gap if the name is ever reused."""
    stale = set(EXCLUDED) - _workspace_packages()

    assert not stale, f"EXCLUDED names packages that no longer exist: {sorted(stale)}"


def test_published_sdk_wheel_carries_only_the_capture_path() -> None:
    """The published wheel must never regain a proprietary package.

    A Python wheel ships readable source. Up to 0.6.3 the SDK and the backend image
    shared one bundle list, so ``pip install valuemaxx`` handed over the binding
    cascade, eval, optimization and reconciliation as ``.py`` files anyone could read.
    Those versions are permanently public; this rule is what stops the next one being.

    Widening ``_SDK_BUNDLE`` is a product decision (it re-publishes proprietary logic),
    so it has to break this test rather than pass quietly.
    """
    shipped = _bundled("sdk")

    assert shipped == SDK_ONLY, (
        f"the PUBLISHED wheel would ship {sorted(shipped - SDK_ONLY)} beyond the capture "
        "path. A wheel is readable source: anything here is public the moment it is "
        "released, permanently. Backend-only modules belong in _BACKEND_BUNDLE."
    )


def test_the_backend_bundle_is_a_superset_of_the_sdk_bundle() -> None:
    """The image must contain everything the SDK does, or `valuemaxx[server]` cannot boot."""
    assert _bundled("sdk") <= _bundled("backend")


def _sdk_bundled_modules() -> set[str]:
    """The `valuemaxx.*` modules the PUBLISHED wheel actually carries."""
    source = _BUNDLER.read_text()
    sdk_block = source[source.index("_SDK_BUNDLE") : source.index("_BACKEND_BUNDLE")]
    force_included = set(re.findall(r'"valuemaxx/([a-z_]+)"', sdk_block))
    # `sdk` is the package being built, not force-included into itself.
    return force_included | {"sdk"}


def _declared_console_scripts() -> dict[str, str]:
    """Every console script the published SDK declares, mapped to its module root."""
    pyproject = (_ROOT / "sdks" / "python" / "pyproject.toml").read_text()
    if "[project.scripts]" not in pyproject:
        return {}  # no scripts declared is the safe state, not an error
    block = pyproject[pyproject.index("[project.scripts]") :]
    block = block[: block.index("\n[")] if "\n[" in block else block
    found: dict[str, str] = {}
    for name, target in re.findall(r"^([a-z0-9-]+) = \"(valuemaxx\.[^\"]+)\"", block, re.M):
        found[name] = target.split(".")[1]
    return found


def test_every_console_script_points_at_a_module_the_wheel_ships() -> None:
    """test_every_console_script_points_at_a_module_the_wheel_ships: no dead commands.

    A console script whose module is not in the wheel installs fine and dies on first
    run with ModuleNotFoundError. That is worse than the command not existing, because
    the user has no way to tell a broken install from a broken product.

    It happened: narrowing the bundle to stop publishing the backend left
    `valuemaxx = valuemaxx.cli._entry:main` and
    `valuemaxx-eval-runner = valuemaxx.eval_runner.__main__:main` declared while
    shipping neither module. Ship the module or drop the script — never one without
    the other.
    """
    shipped = _sdk_bundled_modules()
    dead = {
        name: module
        for name, module in _declared_console_scripts().items()
        if module not in shipped
    }
    assert dead == {}, (
        f"console scripts point at modules the SDK wheel does not ship: {dead}. "
        f"Wheel carries: {sorted(shipped)}"
    )


def test_dev_pyproject_carries_no_release_bundle_table() -> None:
    """test_dev_pyproject_carries_no_release_bundle_table: it breaks editable installs.

    ``bundle_for_release.py`` appends a hatch ``force-include`` table right before
    ``uv build`` and it must never be committed: uv materialises force-included dirs as
    STATIC COPIES that shadow the editable workspace packages, so an edit under
    ``packages/`` silently stops taking effect.

    ``scripts/bundle_for_release.py --check`` already says this, but only the release
    script runs it. This puts the same assertion in the ordinary suite, because the way
    it got committed was someone (me) running ``--target=sdk`` to inspect a wheel and
    then committing the tree — and the symptom was a phantom ImportError an hour later,
    not anything that pointed at the cause.
    """
    pyproject = (_ROOT / "sdks" / "python" / "pyproject.toml").read_text()
    assert "[tool.hatch.build.targets.wheel.force-include]" not in pyproject, (
        "the release-only bundle table is committed; run "
        "`uv run python scripts/bundle_for_release.py --check` and remove it"
    )
