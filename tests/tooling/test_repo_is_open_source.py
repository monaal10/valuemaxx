"""The whole repository is Apache-2.0, and its README works without a hosted service.

Until 2026-11-02 only the SDKs, core and gateway were open, mirrored out by a script
into monaal10/valuemaxx-gateway, and everything else was "LicenseRef-Proprietary".
The repository itself is now public. A package left marked proprietary would tell
every reader they may not use code they can plainly see, so no marker may survive.

The hosted app and gateway were taken down the same day, so the README's getting
started must point at a backend and gateway you run yourself, not at hosts that no
longer answer.
"""

from __future__ import annotations

import json
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RETIRED_HOSTS = ("app.valuemaxx.dev", "api.valuemaxx.dev", "gw.valuemaxx.dev")


def _tracked(pattern: str) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", pattern], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [ROOT / line for line in out.splitlines() if line]


def test_the_licence_is_apache_2() -> None:
    licence = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in licence
    assert "Version 2.0, January 2004" in licence
    assert "All rights reserved" not in licence
    assert "proprietary" not in licence.lower()


def test_every_python_package_declares_apache_2() -> None:
    manifests = _tracked("*pyproject.toml")
    assert len(manifests) > 10, "too few pyproject.toml files; the scan is broken"
    for manifest in manifests:
        project = tomllib.loads(manifest.read_text(encoding="utf-8")).get("project")
        if project is None:
            continue
        assert project.get("license") == "Apache-2.0", (
            f"{manifest.relative_to(ROOT)} declares {project.get('license')!r}"
        )


def test_every_published_npm_package_declares_apache_2() -> None:
    """A private package never ships, so only the ones npm would publish must say."""
    for manifest in _tracked("*package.json"):
        package = json.loads(manifest.read_text(encoding="utf-8"))
        if package.get("private") is True:
            continue
        assert package.get("license") == "Apache-2.0", (
            f"{manifest.relative_to(ROOT)} declares {package.get('license')!r}"
        )


def test_the_readme_sends_nobody_to_a_retired_host() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for host in RETIRED_HOSTS:
        assert host not in readme, f"README.md still points at {host}"
