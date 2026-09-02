"""valuemaxx.sdk — the one-line Python SDK that fails open (§5.1, H9).

``import valuemaxx.sdk as valuemaxx; valuemaxx.init(...)`` instruments cost capture
in one call and NEVER crashes the host. A thin façade over ``valuemaxx.capture``:

  * :func:`init` — validate config, self-test SDK versions (warn + degrade on a bad
    one), instrument the injected client's transport (instance-scoped, H1), fail-open;
  * :func:`run` — ``with run(run_id=...)`` binds the ambient run for capture.

Content is OFF by default (§9.1); the ingest key is a SecretStr never logged.

**What this exports, and why so little.** Only what a host application calls: turn
capture on, name a unit of work, and the types those two need. ``run`` is re-exported
here so the entry point matches the TypeScript SDK's ``import { init, run }`` — the two
SDKs expose the same names for the same operations.

:mod:`valuemaxx.sdk.scaffold` (reversible injection of the ``init()`` call site) is
still importable and is used by ``apps/cli``, but it is a codegen tool rather than a
runtime API, so it is not part of the public surface — the TypeScript SDK keeps its
equivalent in ``bin.ts`` for the same reason. :mod:`valuemaxx.sdk.track` likewise stays
importable; ``run`` is the supported spelling.

An export is a promise to keep something working, so this list is the promise and
nothing more.
"""

from __future__ import annotations

from valuemaxx.sdk._bootstrap import InitResult, init
from valuemaxx.sdk.config import EffectiveConfig, InitConfig
from valuemaxx.sdk.outcomes import OutcomeRecorderConfig, record_outcome_now
from valuemaxx.sdk.track import run

__all__ = [
    "EffectiveConfig",
    "InitConfig",
    "InitResult",
    "OutcomeRecorderConfig",
    "init",
    "record_outcome_now",
    "run",
]
