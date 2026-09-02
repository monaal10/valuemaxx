"""Inject the single-wheel bundle config into the published ``valuemaxx`` package.

valuemaxx ships ONE PyPI package (``valuemaxx``) that bundles every ``valuemaxx.*``
module, so ``pip install valuemaxx`` is a self-contained SDK and ``pip install
valuemaxx[cli]`` adds the CLI/backend — without publishing ~15 separate internal
packages. But the bundling uses hatchling ``force-include``, and uv's *editable* install
materializes force-included dirs as STATIC COPIES that shadow the live editable
workspace packages (``valuemaxx-server`` -> ``apps/server`` …), breaking dev: an edit
under ``apps/`` would not take effect without a re-sync.

So the bundle is **release-only**: the dev ``sdks/python/pyproject.toml`` ships just
``valuemaxx.sdk`` (clean editable installs), and this script appends the
``[tool.hatch.build.targets.wheel.force-include]`` table to that pyproject right before
``uv build`` in the release workflow. Idempotent; ``--check`` verifies the dev pyproject
is in its clean (un-bundled) state, which CI can assert so the bundle never leaks into a
committed file.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PYPROJECT = _REPO_ROOT / "sdks" / "python" / "pyproject.toml"

# The marker line the bundle table is appended under (also how --check detects it).
_MARKER = "[tool.hatch.build.targets.wheel.force-include]"

# TWO artifacts are built from this workspace, and they must NOT carry the same modules.
#
#   sdk      -> the wheel published to PyPI. Runs inside the CUSTOMER'S process.
#   backend  -> the wheel baked into fly/app/Dockerfile and installed as
#               `valuemaxx[server]`. Runs only on OUR infrastructure.
#
# Python wheels ship readable source; there is no compilation step to hide behind. So the
# only way not to distribute proprietary logic is not to put it in the published wheel.
# Up to 0.6.3 both artifacts used one list, and `pip install valuemaxx` therefore handed
# over the binding cascade, eval, optimization and reconciliation as readable .py files.
#
# Those versions are permanently public — PyPI blocks filename reuse and npm blocks
# unpublish above 300 weekly downloads. This narrows what goes out from here; it does not
# recall what already went.

# What the SDK needs in the customer's process, and nothing else. This is exactly the
# import closure: valuemaxx.sdk -> capture, core; capture -> capabilities, core.
# Adding a package here re-opens the leak and needs the same decision behind it.
#
# `valuemaxx.domain` is deliberately absent and cannot be added by accident: nothing in
# this closure imports it, because the contract/domain split made the direction one-way.
# That is why the backend's model — the optimization state machine, the binding
# cascade's results, the application ramp schedule — no longer rides along.
_SDK_BUNDLE: tuple[tuple[str, str], ...] = (
    ("../../packages/core/src/valuemaxx/core", "valuemaxx/core"),
    ("../../packages/capabilities/src/valuemaxx/capabilities", "valuemaxx/capabilities"),
    ("../../packages/capture/src/valuemaxx/capture", "valuemaxx/capture"),
)

# The backend image. Everything, because `valuemaxx[server]` must boot. A package missing
# here builds a clean image that dies at startup with ModuleNotFoundError — that is what
# happened to valuemaxx.auth and valuemaxx.optimization, and why
# tests/tooling/test_release_bundle.py exists. This wheel is never published.
_BACKEND_BUNDLE: tuple[tuple[str, str], ...] = (
    *_SDK_BUNDLE,
    ("../../packages/domain/src/valuemaxx/domain", "valuemaxx/domain"),
    ("../../packages/outcomes/src/valuemaxx/outcomes", "valuemaxx/outcomes"),
    ("../../packages/attribution/src/valuemaxx/attribution", "valuemaxx/attribution"),
    ("../../packages/reconciliation/src/valuemaxx/reconciliation", "valuemaxx/reconciliation"),
    ("../../packages/allocation/src/valuemaxx/allocation", "valuemaxx/allocation"),
    ("../../packages/metrics/src/valuemaxx/metrics", "valuemaxx/metrics"),
    ("../../packages/eval/src/valuemaxx/eval", "valuemaxx/eval"),
    ("../../packages/onboarding/src/valuemaxx/onboarding", "valuemaxx/onboarding"),
    ("../../packages/store/src/valuemaxx/store", "valuemaxx/store"),
    ("../../packages/optimization/src/valuemaxx/optimization", "valuemaxx/optimization"),
    ("../../packages/auth/src/valuemaxx/auth", "valuemaxx/auth"),
    (
        "../../apps/agent_integrability/src/valuemaxx/agent_integrability",
        "valuemaxx/agent_integrability",
    ),
    ("../../apps/api/src/valuemaxx/api", "valuemaxx/api"),
    ("../../apps/eval_runner/src/valuemaxx/eval_runner", "valuemaxx/eval_runner"),
    ("../../apps/mcp/src/valuemaxx/mcp", "valuemaxx/mcp"),
    ("../../apps/notify/src/valuemaxx/notify", "valuemaxx/notify"),
    ("../../apps/server/src/valuemaxx/server", "valuemaxx/server"),
    ("../../apps/cli/src/valuemaxx/cli", "valuemaxx/cli"),
)

_TARGETS: dict[str, tuple[tuple[str, str], ...]] = {
    "sdk": _SDK_BUNDLE,
    "backend": _BACKEND_BUNDLE,
}


def _bundle_block(target: str) -> str:
    lines = [_MARKER]
    lines += [f'"{src}" = "{dst}"' for src, dst in _TARGETS[target]]
    return "\n".join(lines) + "\n"


def inject(target: str) -> None:
    """Append the force-include bundle table for ``target`` to the SDK pyproject."""
    text = _PYPROJECT.read_text()
    if _MARKER in text:
        return  # already bundled — idempotent
    if not text.endswith("\n"):
        text += "\n"
    _PYPROJECT.write_text(text + "\n" + _bundle_block(target))


def check() -> int:
    """Return 0 iff the committed pyproject is in its clean (un-bundled) dev state."""
    if _MARKER in _PYPROJECT.read_text():
        sys.stderr.write(
            "sdks/python/pyproject.toml contains the release-only bundle table; "
            "it must NOT be committed (it breaks editable dev). Remove it.\n"
        )
        return 1
    return 0


def main(argv: list[str]) -> int:
    if "--check" in argv:
        return check()
    target = "sdk"
    for arg in argv:
        if arg.startswith("--target="):
            target = arg.split("=", 1)[1]
    if target not in _TARGETS:
        sys.stderr.write(f"unknown --target={target!r}; expected one of {sorted(_TARGETS)}\n")
        return 2
    inject(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
