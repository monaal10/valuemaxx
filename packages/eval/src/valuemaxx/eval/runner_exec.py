"""The impure half of the runner: actually starting the customer's command.

:mod:`valuemaxx.eval.runner` is pure and takes a ``launch`` callable. This is the
production implementation of that seam — the only place a subprocess is started or a
file is read — kept separate so the decision logic stays testable without a shell.

Three deliberate choices:

* **No shell.** The command is argv and is executed directly. It comes from a repo scan
  a human confirmed; running it through a shell would turn that stored string into a
  code execution surface.
* **The environment is replaced, not inherited blindly.** The caller passes exactly the
  environment the command should see, so a stray ``OPENAI_BASE_URL`` already set on the
  runner cannot quietly send an arm to the wrong place.
* **A missing output file is not an error to raise.** It is reported as ``output=None``
  and becomes a typed ``not_evaluated`` reason upstream, because a harness that exits 0
  and writes nothing is a non-result, not a crash.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

from valuemaxx.eval.runner import LaunchResult

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class SubprocessLauncher:
    """Run the customer's eval command in ``cwd`` and read the file it writes."""

    cwd: Path
    output_path: str
    #: Where to write the command's own stdout/stderr, for the operator debugging a
    #: `dispatch_failed`. It stays on the customer's runner: their harness prints their
    #: prompts and outputs, and none of that belongs in a result we receive.
    log_path: Path | None = None

    def __call__(
        self,
        *,
        command: tuple[str, ...],
        env: dict[str, str],
        timeout_seconds: int,
    ) -> LaunchResult:
        """Run ``command`` and return its exit code and the output file's contents."""
        target = self.cwd / self.output_path
        # A stale file from a previous arm would be read as this arm's result, which is
        # the quietest possible way to compare a configuration against itself.
        target.unlink(missing_ok=True)
        try:
            completed = subprocess.run(
                command,
                cwd=self.cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return LaunchResult(exit_code=124, output=None, timed_out=True)
        if self.log_path is not None:
            with self.log_path.open("a", encoding="utf-8") as log:
                log.write(f"$ {' '.join(command)}\n")
                log.write(f"exit={completed.returncode}\n")
                log.write(completed.stdout)
                log.write(completed.stderr)
        output = target.read_text(encoding="utf-8") if target.exists() else None
        return LaunchResult(exit_code=completed.returncode, output=output, timed_out=False)
