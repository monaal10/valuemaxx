"""The cross-language run_id carry contract — T2 baggage key + T3 injected field.

Both SDKs (Python + TypeScript) automate deterministic binding by stamping the active
run_id onto an outbound channel: W3C baggage for a live service hop (T2), and a named
external call's kwargs for a delayed webhook round-trip (T3). The *key* they stamp under
must be identical across languages and identical to what the attribution cascade reads
back, or a carried run_id is silently dropped.

This module is the single source of truth for those two constants:

* :data:`BAGGAGE_RUN_ID_KEY` — the W3C-baggage key the T2 producer stamps and the
  :class:`~valuemaxx.attribution.binding.t2_baggage.BaggageResolver` reads.
* :data:`INJECTED_RUN_ID_FIELD` — the default dotted passthrough path the T3 injector
  merges run_id into, and the field onboarding proposes in ``run_id_injection``.
* :data:`RUN_ID_HEADER` — the HTTP header the SDKs stamp the active run id onto for a
  call proxied through the capture gateway, and the one the gateway reads back. Same
  contract as the other two, different channel: T1 direct, rather than T2 baggage
  across a hop or T3 round-trip through a third party.
* :data:`OUTCOME_PATH`, :data:`OUTCOME_KEY_HEADER` and :data:`OUTCOME_FIELDS` — the
  outcome call both SDKs make. Same reason as the constants above: two producers and one
  consumer must agree, and they agreed only because two files were written an hour apart.
* :class:`RunIdInjectionSpec` — one declared T3 round-trip: which call to wrap, where to
  stamp, and where the run_id comes back. It sits beside the constants rather than with
  the outcome rules because the producer needs it and the producer ships open source;
  ``OutcomeRule`` merely holds one.

:func:`generate_wire_fixture` serialises both into the JSON fixture the TypeScript SDK
consumes; CI regenerates it and ``git diff --exit-code``s it, so a drift between the
Python constants and the TS copy fails the build (mirrors the semconv fixture, H3).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path

BAGGAGE_RUN_ID_KEY: Final = "valuemaxx.run_id"
"""The W3C-baggage key the active run id rides across a live service hop (T2)."""

RUN_ID_HEADER: Final = "x-vmx-run-id"
"""The HTTP header carrying the active run id on a call proxied through the gateway."""

INJECTED_RUN_ID_FIELD: Final = "metadata.atm_run_id"
"""The default dotted passthrough path the run id is merged into on an outbound call (T3)."""


OUTCOME_PATH: Final = "/v1/outcome"
"""The gateway route an SDK posts an outcome to; it forwards to the backend's alias.

Not the backend's ``/bind_outcome``: that takes a full OutcomeEvent and a second address,
and a host should configure ONE base URL.
"""

OUTCOME_KEY_HEADER: Final = "x-vmx-key"
"""The gateway's per-tenant key header. The key identifies the tenant; no tenant id rides."""

OUTCOME_FIELDS: Final = (
    "entity",
    "identifier",
    "name",
    "occurred_at",
    "run_id",
    "signal",
    "value",
)
"""Every field an SDK may put in an outcome body, sorted.

What is ABSENT is the point. No ``binding`` or ``tier``: the cascade decides how much to
trust the link and revalidates the run id first. No ``signal_class``: the system owns
that classification, and a caller stamping ``outcome_confirmed`` is asserting trust in
its own event — the thing ``signal_class_never_user_set`` forbids. No ``tenant_id``: the
key carries it.
"""


def outcome_timestamp(moment: datetime) -> str:
    """Encode an instant the way BOTH SDKs must put it on the wire.

    Python's ``isoformat()`` yields ``+00:00`` and JavaScript's ``toISOString()`` yields
    ``.000Z``. Both are valid ISO 8601 for the same instant, they are different bytes,
    and the backend parses either — so the two SDKs quietly recorded the same outcome
    with two different timestamps and nothing failed. The carry-parity golden caught it.

    TypeScript cannot readily emit the ``+00:00`` form, so the canonical encoding is the
    JavaScript one and Python conforms: UTC, milliseconds, ``Z``.
    """
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class RunIdInjectionSpec:
    """The T3 round-trip block (§6.1): stamp run_id outbound, recover it inbound.

    ``sdk_call`` is the outbound symbol we auto-wrap (e.g. ``stripe.PaymentIntent.create``);
    ``inject_into`` is the passthrough path we merge run_id into (e.g. ``metadata.run_id``);
    ``webhook_event`` is the echo event; ``extract_from`` is where run_id comes back.
    """

    sdk_call: str
    inject_into: str
    webhook_event: str
    extract_from: str


def generate_wire_fixture(path: Path) -> None:
    """Write ``{baggage_run_id_key, injected_run_id_field}`` to ``path`` (byte-stable).

    CI regenerates this and runs ``git diff --exit-code`` so any drift between the
    constants here and the committed fixture (and the TypeScript copy the SDK bundles)
    fails the build before the TS job runs — the two run_id producers cannot diverge.
    """
    payload = {
        "baggage_run_id_key": BAGGAGE_RUN_ID_KEY,
        "injected_run_id_field": INJECTED_RUN_ID_FIELD,
        "run_id_header": RUN_ID_HEADER,
        "outcome_path": OUTCOME_PATH,
        "outcome_key_header": OUTCOME_KEY_HEADER,
        "outcome_fields": list(OUTCOME_FIELDS),
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


__all__ = [
    "BAGGAGE_RUN_ID_KEY",
    "INJECTED_RUN_ID_FIELD",
    "OUTCOME_FIELDS",
    "OUTCOME_KEY_HEADER",
    "OUTCOME_PATH",
    "RUN_ID_HEADER",
    "RunIdInjectionSpec",
    "generate_wire_fixture",
    "outcome_timestamp",
]
