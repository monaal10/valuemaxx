"""``record_outcome_now`` — tell valuemaxx a unit of work produced its outcome.

The mirror of TypeScript's ``recordOutcomeNow``, field for field on the wire. Plenty of
hosts have no patchable "done" function: a workflow step reaches its terminal state as a
return value inside a closure, a queue consumer acks a message, a chat turn resolves.
Those call sites own nothing to wrap, so without a direct call they could bind runs
perfectly and still never record the outcome those runs exist to explain — leaving cost
per outcome null forever.

Two honesty properties, both deliberate and both asserted in the tests:

* the binding **tier is left null** for the backend cascade to decide, and it revalidates
  the run id before deciding. A caller cannot promote its own outcome to billing-grade.
* the **entity keys come from the ambient run scope**, not the call site, because that is
  what lets one unit of work span several runs. They cannot be backfilled.

Unlike the fail-open capture path this RAISES on a failed POST: a direct caller has a
``try``/``except`` and owns the decision. Wrap it in one — recording an outcome must
never turn a working feature into a broken one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

from valuemaxx.core.context import active_entity_keys, active_run_id

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from valuemaxx.core.ids import TenantId

_BIND_OUTCOME_PATH = "/bind_outcome"
_INGEST_KEY_HEADER = "x-api-key"
_DEFAULT_SIGNAL_CLASS = "outcome_confirmed"
_SOURCE = "valuemaxx-sdk"


class _Response(Protocol):
    """The minimum an injected poster's return value must expose."""

    @property
    def status_code(self) -> int: ...


class _Post(Protocol):
    """The injected transport: POST a body and hand back something with a status."""

    def __call__(self, url: str, headers: Mapping[str, str], body: bytes) -> _Response: ...


@dataclass(frozen=True, slots=True)
class OutcomeRecorderConfig:
    """What the recorder needs to reach the backend.

    ``endpoint`` is the same base URL ``init()`` takes; ``/bind_outcome`` is appended.
    ``post``, ``now`` and ``new_id`` are injectable so tests stay deterministic.
    """

    tenant_id: TenantId
    ingest_key: str
    endpoint: str
    post: _Post
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    new_id: Callable[[], str] = field(default=lambda: uuid4().hex)


def record_outcome_now(
    name: str,
    *,
    config: OutcomeRecorderConfig,
    signal: str | None = None,
) -> None:
    """Record one outcome NOW, bound to whatever run is ambient at this moment."""
    run_id = active_run_id.get()
    entity_keys = active_entity_keys.get() or {}
    body = {
        "tenant_id": str(config.tenant_id),
        "id": config.new_id(),
        "name": name,
        "signal_class": signal or _DEFAULT_SIGNAL_CLASS,
        "value": None,
        "occurred_at": config.now().isoformat(),
        # Tier is null ON PURPOSE: the backend cascade decides it and revalidates the
        # run id. A caller cannot promote its own outcome to a billing-grade tier.
        "binding": {
            "run_id": str(run_id) if run_id is not None else None,
            "tier": None,
            "bound_by": None,
        },
        "entity_keys": [[key, value] for key, value in entity_keys.items()],
        "correlation_id": None,
        "source": _SOURCE,
        "raw": {},
    }
    url = f"{config.endpoint.rstrip('/')}{_BIND_OUTCOME_PATH}"
    headers = {"content-type": "application/json", _INGEST_KEY_HEADER: config.ingest_key}
    response = config.post(url, headers, json.dumps(body).encode())
    if not 200 <= response.status_code < 300:
        raise RuntimeError(f"bind_outcome responded {response.status_code}")


__all__ = ["OutcomeRecorderConfig", "record_outcome_now"]
