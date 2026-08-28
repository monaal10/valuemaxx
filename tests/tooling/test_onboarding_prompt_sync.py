"""The console's agent prompt and the repo's PROMPTS.md must not drift apart.

They already did once: the console gained a gated, conversational structure while
``docs/onboarding/PROMPTS.md`` still carried the older linear task list, so the two
places a customer can read the same instructions disagreed about what the agent
should do.

Prompt 1 is therefore GENERATED from the console source. This test fails when the
checked-in doc no longer matches, which is the only way that stays true.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SYNC = REPO_ROOT / "scripts" / "sync_onboarding_prompt.mjs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_prompts_md_matches_the_console_prompt() -> None:
    result = subprocess.run(
        [str(shutil.which("node")), str(SYNC), "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, (
        f"{result.stdout}{result.stderr}\nRun: node scripts/sync_onboarding_prompt.mjs"
    )
