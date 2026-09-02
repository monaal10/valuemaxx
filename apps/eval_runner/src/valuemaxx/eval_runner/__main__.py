"""``valuemaxx-eval-runner`` — run a customer's eval suite once per arm, in their CI.

Installed on THEIR runner via ``uvx``, so it stays thin: the typed contract and the
adapters, nothing else. It reads their source not at all, holds their provider keys not
at all — those stay in their CI secrets and are used by their own code — and changes
only the environment their command runs in.

Exit code is 0 for a decided run and 1 for a ``not_evaluated`` one, so a CI step can
tell "the comparison did not happen" from "the comparison happened". Neither means the
candidate failed: that is a verdict, and verdicts are made server-side.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from valuemaxx.domain.eval import EvalRunPayload
from valuemaxx.eval.runner import run_eval_job
from valuemaxx.eval.runner_exec import SubprocessLauncher


def main(argv: list[str] | None = None) -> int:
    """Run the job named by ``--job`` and write its result."""
    parser = argparse.ArgumentParser(
        prog="valuemaxx-eval-runner",
        description="Run a customer eval suite once per experiment arm.",
    )
    parser.add_argument("--job", required=True, type=Path, help="the dispatched job file")
    parser.add_argument("--out", type=Path, help="where to write the canonical result")
    parser.add_argument("--log", type=Path, help="where the command's own output goes")
    args = parser.parse_args(argv)

    # The typed contract the exchange endpoint returns, read as-is. Validating it here
    # means a malformed job fails before anything is spawned, not halfway through an arm.
    payload = EvalRunPayload.model_validate_json(args.job.read_text(encoding="utf-8"))

    # Start from this process's environment so their secrets, PATH and toolchain reach
    # the command; the runner then overwrites only the base-url variables that address
    # the arm, and the harness cache variables that stop the second arm replaying the
    # first arm's responses.
    base_env = {**os.environ, **payload.env}

    result = run_eval_job(
        payload.job,
        spec=payload.spec,
        job_token=payload.job_token,
        launch=SubprocessLauncher(
            cwd=Path(payload.cwd).expanduser(),
            output_path=payload.spec.output_path,
            log_path=args.log,
        ),
        base_env=base_env,
    )
    rendered = result.model_dump_json(indent=2)
    if args.out is not None:
        args.out.write_text(rendered, encoding="utf-8")
    sys.stdout.write(rendered + "\n")
    return 0 if result.decided else 1


if __name__ == "__main__":
    raise SystemExit(main())
