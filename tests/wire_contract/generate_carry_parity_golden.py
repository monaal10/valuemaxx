"""Regenerate the cross-language parity goldens for T1, T3 and the outcome body.

``baggage_parity_golden.json`` pinned T2 this way and the other three were left asserted
by inspection — which is the weakest link in "both SDKs do the exact same thing", because
each is a place the two producers could diverge silently and nothing would fail.

Each vector set is driven through the REAL Python producer and the result written here.
CI regenerates and ``git diff --exit-code``s it (Python-side drift guard); the TypeScript
parity tests drive the identical vectors and assert byte-identical output (TS-side guard).
Together they pin the two producers to one encoding rather than to one description of it.

Usage:
    uv run python tests/wire_contract/generate_carry_parity_golden.py
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from typing import cast

from valuemaxx.capture.instrument.header import install_run_id_header
from valuemaxx.capture.instrument.injection import install_run_id_injection
from valuemaxx.core import RunId, active_run_id
from valuemaxx.core.context import active_entity_keys
from valuemaxx.core.wire import RunIdInjectionSpec

_HERE = Path(__file__).resolve().parent
GOLDEN = _HERE / "carry_parity_golden.json"

# --- T1: the gateway header ---------------------------------------------------------
# (name, run_id, incoming headers kwarg). A host-supplied run id header must WIN, and an
# absent run must leave the call untouched — both are behaviours, not just encodings.
HEADER_VECTORS: tuple[tuple[str, str | None, dict[str, object]], ...] = (
    ("no_headers", "run-1", {}),
    ("unrelated_headers", "run-2", {"authorization": "Bearer x"}),
    ("host_supplied_wins", "run-3", {"x-vmx-run-id": "explicit"}),
    ("no_active_run", None, {"authorization": "Bearer x"}),
)

# --- T3: injection into a third party's call ----------------------------------------
# (name, run_id, inject_into path, incoming kwargs).
INJECTION_VECTORS: tuple[tuple[str, str | None, str, dict[str, object]], ...] = (
    ("fresh_metadata", "run-1", "metadata.atm_run_id", {}),
    ("existing_metadata", "run-2", "metadata.atm_run_id", {"metadata": {"order": "o1"}}),
    ("stale_replaced", "run-3", "metadata.atm_run_id", {"metadata": {"atm_run_id": "stale"}}),
    ("nested_path", "run-4", "a.b.c", {}),
    ("no_active_run", None, "metadata.atm_run_id", {"metadata": {"order": "o1"}}),
)

# --- the outcome body ---------------------------------------------------------------
# (name, run_id, entity_keys, kwargs passed to record_outcome_now).
OUTCOME_VECTORS: tuple[tuple[str, str | None, dict[str, str], dict[str, object]], ...] = (
    ("minimal", None, {}, {}),
    ("with_run", "run-1", {}, {}),
    ("with_entity", "run-2", {"alt_id": "alt_9"}, {}),
    ("with_value_and_identifier", "run-3", {}, {"value": "129.00", "identifier": "o-42"}),
    ("explicit_signal", "run-4", {}, {"signal": "action_attempted"}),
)

_FIXED_NOW = "2026-09-02T00:00:00+00:00"


def _probe_module(name: str) -> types.ModuleType:
    mod = types.ModuleType(name)

    class Probe:
        @staticmethod
        def call(**kwargs: object) -> dict[str, object]:
            return {"received": kwargs}

    mod.Probe = Probe  # type: ignore[attr-defined]
    sys.modules[name] = mod
    return mod


def _received(mod: types.ModuleType, run_id: str | None, kwargs: dict[str, object]) -> object:
    token = active_run_id.set(RunId(run_id) if run_id is not None else None)
    try:
        result = cast("dict[str, object]", mod.Probe.call(**kwargs))
    finally:
        active_run_id.reset(token)
    return result["received"]


def header_golden() -> dict[str, object]:
    """Drive each T1 vector through the real header stamper."""
    out: dict[str, object] = {}
    for index, (name, run_id, headers) in enumerate(HEADER_VECTORS):
        mod = _probe_module(f"header_probe_{index}")
        install_run_id_header([f"header_probe_{index}.Probe.call"])
        out[name] = _received(
            mod, run_id, {"url": "u", **({"headers": dict(headers)} if headers else {})}
        )
    return out


def injection_golden() -> dict[str, object]:
    """Drive each T3 vector through the real injector."""
    out: dict[str, object] = {}
    for index, (name, run_id, inject_into, kwargs) in enumerate(INJECTION_VECTORS):
        mod = _probe_module(f"injection_probe_{index}")
        install_run_id_injection(
            [
                RunIdInjectionSpec(
                    sdk_call=f"injection_probe_{index}.Probe.call",
                    inject_into=inject_into,
                    webhook_event="e",
                    extract_from="x",
                )
            ]
        )
        out[name] = _received(mod, run_id, dict(kwargs))
    return out


def outcome_golden() -> dict[str, object]:
    """Build each outcome body through the real recorder, capturing the POST."""
    from valuemaxx.sdk.outcomes import OutcomeRecorderConfig, record_outcome_now

    captured: list[dict[str, object]] = []

    class _Response:
        status_code = 202

    def _post(url: str, headers: dict[str, str], body: bytes) -> _Response:
        captured.append({"url": url, "headers": dict(headers), "body": json.loads(body)})
        return _Response()

    from datetime import UTC, datetime

    config = OutcomeRecorderConfig(
        ingest_key="ingest-key-1",
        endpoint="https://gw.valuemaxx.dev",
        post=_post,  # type: ignore[arg-type]
        now=lambda: datetime(2026, 9, 2, tzinfo=UTC),
    )
    out: dict[str, object] = {}
    for name, run_id, entity_keys, kwargs in OUTCOME_VECTORS:
        captured.clear()
        run_token = active_run_id.set(RunId(run_id) if run_id is not None else None)
        keys_token = active_entity_keys.set(dict(entity_keys) if entity_keys else None)
        try:
            record_outcome_now("order_fulfilled", config=config, **kwargs)  # type: ignore[arg-type]
        finally:
            active_entity_keys.reset(keys_token)
            active_run_id.reset(run_token)
        out[name] = captured[0]
    return out


def main() -> None:
    """Write the three goldens as one byte-stable document."""
    payload = {
        "fixed_now": _FIXED_NOW,
        "t1_header": header_golden(),
        "t3_injection": injection_golden(),
        "outcome_body": outcome_golden(),
    }
    GOLDEN.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
