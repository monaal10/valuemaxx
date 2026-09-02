"""OUT-B/OUT-C: live instrumentation — function patching, emission, and run_id injection.

This sub-package owns the runtime side of outcome capture: ``wrapt`` patches of declared
functions/HTTP/ORM-save sites (:mod:`~valuemaxx.outcomes.instrument.functions`), and the
:class:`~valuemaxx.outcomes.instrument.emitter.OutcomeEmitter` that turns a match into a
signal-classed :class:`~valuemaxx.core.OutcomeEvent`. Every path fails open: an internal
error is logged and dropped, never propagated into the instrumented host call.

The producer half of the run_id carry — T2 baggage and T3 injection — is in
:mod:`valuemaxx.capture.instrument`, which is published open source. Nothing here
re-exports it: a logic package importing a sibling is what ``dependency_direction``
forbids, and the one caller (the SDK) imports it directly anyway.
"""

from __future__ import annotations

from valuemaxx.outcomes.instrument.emitter import EmitRequest, OutcomeEmitter
from valuemaxx.outcomes.instrument.functions import (
    FunctionInstallReport,
    install_function_rules,
)

__all__ = [
    "EmitRequest",
    "FunctionInstallReport",
    "OutcomeEmitter",
    "install_function_rules",
]
