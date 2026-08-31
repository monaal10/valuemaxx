"""The runner's command-line entry point, as a customer's CI invokes it."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from uuid import uuid4

from valuemaxx.eval_runner.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path


def _job_file(tmp_path: Path, *, command: list[str]) -> Path:
    job = {
        "job": {
            "tenant_id": str(uuid4()),
            "job_id": "job_1",
            "experiment_id": "exp_1",
            "call_site_id": "cs_1",
            "arms": [
                {"variant": "incumbent", "config_identity": "a" * 64},
                {"variant": "candidate", "config_identity": "b" * 64},
            ],
            "gateway_url": "https://gw.test",
            "result_url": "https://api.test/v1/eval-runs/job_1",
            "deadline": "2026-09-01T00:00:00+00:00",
        },
        "spec": {
            "command": command,
            "output_path": "out.json",
            "output_format": "promptfoo",
            "base_urls": [{"env_var": "ANTHROPIC_BASE_URL", "provider": "anthropic"}],
            "timeout_seconds": 60,
        },
        "cwd": str(tmp_path),
        "job_token": "jt_a1b2",
        "env": {},
    }
    path = tmp_path / "job.json"
    path.write_text(json.dumps(job), encoding="utf-8")
    return path


def _promptfoo_row(index: int) -> dict[str, object]:
    return {
        "testIdx": index,
        "success": True,
        "testCase": {"description": f"case-{index}"},
        "gradingResult": {
            "pass": True,
            "componentResults": [{"pass": True, "assertion": {"type": "contains"}}],
        },
    }


def test_a_decided_run_writes_the_result_and_exits_zero(tmp_path: Path) -> None:
    payload = json.dumps({"results": {"results": [_promptfoo_row(0), _promptfoo_row(1)]}})
    job = _job_file(
        tmp_path,
        command=["python", "-c", f"open('out.json','w').write({payload!r})"],
    )
    out = tmp_path / "result.json"

    assert main(["--job", str(job), "--out", str(out)]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["not_evaluated"] is None
    assert {arm["variant"] for arm in result["arms"]} == {"incumbent", "candidate"}


def test_a_command_that_fails_exits_one_without_claiming_the_candidate_failed(
    tmp_path: Path,
) -> None:
    """Non-zero here means the comparison did not happen, never that the model is bad."""
    job = _job_file(tmp_path, command=["python", "-c", "raise SystemExit(3)"])
    out = tmp_path / "result.json"

    assert main(["--job", str(job), "--out", str(out)]) == 1
    assert json.loads(out.read_text(encoding="utf-8"))["not_evaluated"] == "dispatch_failed"


def test_each_arm_is_given_its_own_gateway_base_url(tmp_path: Path) -> None:
    """The one thing the runner changes about their environment."""
    payload = json.dumps({"results": {"results": [_promptfoo_row(0)]}})
    script = (
        "import os;"
        "open('seen.txt','a').write(os.environ['ANTHROPIC_BASE_URL'] + chr(10));"
        f"open('out.json','w').write({payload!r})"
    )
    job = _job_file(tmp_path, command=["python", "-c", script])

    assert main(["--job", str(job)]) == 0
    seen = (tmp_path / "seen.txt").read_text(encoding="utf-8").split()
    assert seen == [
        "https://gw.test/x/jt_a1b2/incumbent/anthropic",
        "https://gw.test/x/jt_a1b2/candidate/anthropic",
    ]
