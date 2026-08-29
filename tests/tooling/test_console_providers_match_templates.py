"""The console's connect list and the shipped provider templates must not drift.

A provider offered in the console with no template behind it produces a connection that
verifies deliveries and then has no rule to turn them into an outcome — a 200, a stored
row, and nothing in the denominator. A template with no console entry is a provider
nobody can connect without curl.

Both directions are failures, so both are checked here.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = REPO_ROOT / "packages/outcomes/src/valuemaxx/outcomes/providers"
CONSOLE = REPO_ROOT / "web/console/src/lib/providers.ts"


def _shipped() -> set[str]:
    return {path.stem for path in TEMPLATES.glob("*.yaml")}


def _offered() -> set[str]:
    source = CONSOLE.read_text(encoding="utf-8")
    return set(re.findall(r'^\s*id:\s*"([^"]+)"', source, re.MULTILINE))


def test_every_provider_the_console_offers_has_a_template() -> None:
    missing = _offered() - _shipped()
    assert not missing, (
        f"the console offers {sorted(missing)} with no rule template; a connection to "
        "one would verify deliveries and bind nothing"
    )


def test_every_shipped_template_is_reachable_from_the_console() -> None:
    unreachable = _shipped() - _offered()
    assert not unreachable, (
        f"{sorted(unreachable)} ship a rule template but cannot be connected in the "
        "console, so reaching them needs curl"
    )
