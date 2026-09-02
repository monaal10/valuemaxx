"""Producer-side run-id carry: stamp the active run_id onto outgoing calls.

Two mechanisms, both fail-open. :mod:`~valuemaxx.capture.instrument.baggage` adds a
W3C ``baggage`` header to outbound HTTP (T2); :mod:`~valuemaxx.capture.instrument.injection`
merges the run_id into a third-party SDK call's passthrough field so it comes back on
the webhook (T3).

They live in ``capture`` because they are producer concerns — the same side of the wire
as the emitter — and because ``capture`` is published open source while the rules engine
that consumes what they carry is not.
"""

from __future__ import annotations

from valuemaxx.capture.instrument.baggage import install_run_id_baggage
from valuemaxx.capture.instrument.injection import InjectionReport, install_run_id_injection

__all__ = ["InjectionReport", "install_run_id_baggage", "install_run_id_injection"]
