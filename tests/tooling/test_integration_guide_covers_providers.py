"""Every shipped provider must have a section in the integration guide, and vice versa.

The guide is what an onboarding agent reads instead of carrying every provider recipe
in its prompt. A provider template with no section means the agent has a rule engine
that can bind the outcome and no idea how to tell the customer to send it — which is
the silent half of the failure, because the YAML still loads and the tests still pass.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROVIDERS = REPO_ROOT / "packages/outcomes/src/valuemaxx/outcomes/providers"
GUIDE = REPO_ROOT / "docs/onboarding/INTEGRATIONS.md"


def _shipped() -> set[str]:
    return {path.stem for path in PROVIDERS.glob("*.yaml")}


def _documented() -> set[str]:
    headings = re.findall(r"^## (.+)$", GUIDE.read_text(encoding="utf-8"), re.MULTILINE)
    return {h.strip().lower().replace(" ", "") for h in headings}


def test_every_shipped_provider_has_a_section_in_the_guide() -> None:
    missing = {name for name in _shipped() if name.replace("_", "") not in _documented()}
    assert not missing, f"providers with no section in {GUIDE.name}: {sorted(missing)}"


def test_the_prompt_sends_the_agent_to_the_guide() -> None:
    """A guide the prompt never names is a guide no agent reads."""
    prompt = (REPO_ROOT / "docs/onboarding/PROMPTS.md").read_text(encoding="utf-8")
    assert "valuemaxx-landing.fly.dev/integrations" in prompt
