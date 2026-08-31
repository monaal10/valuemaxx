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

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_BUNDLER = _ROOT / "scripts" / "bundle_for_release.py"

EXCLUDED: dict[str, str] = {
    # Its own deployable, its own image, its own lifecycle. The gateway is the only
    # component on a customer's request path and must be releasable without shipping
    # the backend — putting it in the backend wheel would couple exactly the two
    # things that need to stay independent.
    "gateway": "ships as its own image; must be deployable without the backend",
    # Installed on the CUSTOMER's CI runner via `uvx`, not on our backend. Bundling it
    # into the server wheel would ship a tool nothing there runs, and would tie its
    # release to the backend's - while the whole point is that a customer's repo pins
    # one version of it and we can move independently.
    "eval_runner": "installs on the customer's CI runner via uvx; not part of the backend image",
}


def _bundled() -> set[str]:
    source = _BUNDLER.read_text()
    return set(re.findall(r'"\.\./\.\./(?:packages|apps)/([a-z_]+)/src/valuemaxx/[a-z_]+"', source))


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
    missing = _workspace_packages() - _bundled() - set(EXCLUDED)

    assert not missing, (
        f"{sorted(missing)} are in the workspace but not in the release wheel. "
        "The image will build and then fail to import at startup. Add them to "
        "scripts/bundle_for_release.py, or to EXCLUDED here with the reason."
    )


def test_no_exclusion_outlives_the_package_it_names() -> None:
    """A stale exclusion silently re-permits a real gap if the name is ever reused."""
    stale = set(EXCLUDED) - _workspace_packages()

    assert not stale, f"EXCLUDED names packages that no longer exist: {sorted(stale)}"
