"""Drive the eval runner from a job file — the shape the CI workflow will call.

Usage:
    uv run python scripts/eval_runner_cli.py --job job.json [--out result.json]

The job file carries the `CustomerEvalJob`, the `EvalRunnerSpec`, the working
directory, the job token, and the environment the customer's command should see.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from valuemaxx.core.eval import CustomerEvalJob, EvalRunnerSpec
from valuemaxx.eval.runner import run_eval_job
from valuemaxx.eval.runner_exec import SubprocessLauncher


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a customer eval suite, one arm at a time.")
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--log", type=Path, help="where the command's own output goes")
    args = parser.parse_args()

    payload = json.loads(args.job.read_text(encoding="utf-8"))
    job = CustomerEvalJob.model_validate_json(json.dumps(payload["job"]))
    spec = EvalRunnerSpec.model_validate_json(json.dumps(payload["spec"]))
    cwd = Path(payload["cwd"]).expanduser()

    # Start from this process's environment so the customer's own secrets (their
    # provider key, their PATH, their toolchain) reach the command; the runner then
    # overwrites only the base-url variables that address the arm.
    base_env = {**os.environ, **payload.get("env", {})}

    result = run_eval_job(
        job,
        spec=spec,
        job_token=payload["job_token"],
        launch=SubprocessLauncher(cwd=cwd, output_path=spec.output_path, log_path=args.log),
        base_env=base_env,
    )
    rendered = result.model_dump_json(indent=2)
    if args.out:
        args.out.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered + "\n")
    return 0 if result.decided else 1


if __name__ == "__main__":
    raise SystemExit(main())
