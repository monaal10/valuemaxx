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

from valuemaxx.core.context import active_entity_keys, active_run_id
from valuemaxx.core.wire import (
    OUTCOME_FIELDS,
    OUTCOME_KEY_HEADER,
    OUTCOME_PATH,
    outcome_timestamp,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from decimal import Decimal


# The route, the auth header and the legal field set all come from core.wire, which is
# the single source both SDKs and the gateway read. A literal here would be a third copy.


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

    ingest_key: str
    endpoint: str
    post: _Post
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))


def record_outcome_now(
    name: str,
    *,
    config: OutcomeRecorderConfig,
    value: Decimal | None = None,
    signal: str | None = None,
    identifier: str | None = None,
) -> None:
    """Record one outcome NOW, bound to whatever run is ambient at this moment.

    ``identifier`` is the caller's own id for this outcome and becomes the store's dedup
    key: an at-least-once sender that repeats one overwrites its own row instead of
    inflating the outcome denominator. Omitted, the backend assigns a random id and a
    retry records the outcome twice.
    """
    body: dict[str, object] = {"name": name, "occurred_at": outcome_timestamp(config.now())}

    run_id = active_run_id.get()
    if run_id is not None:
        body["run_id"] = str(run_id)
    entity_keys = active_entity_keys.get()
    if entity_keys:
        body["entity"] = dict(entity_keys)
    if value is not None:
        body["value"] = str(value)
    if signal is not None:
        body["signal"] = signal
    if identifier is not None:
        body["identifier"] = identifier

    # Proves the body cannot grow a field the contract does not allow — a `binding` or
    # `signal_class` here would be the SDK asserting trust the cascade owns.
    assert set(body) <= set(OUTCOME_FIELDS), f"outcome body left the contract: {set(body)}"

    url = f"{config.endpoint.rstrip('/')}{OUTCOME_PATH}"
    headers = {"content-type": "application/json", OUTCOME_KEY_HEADER: config.ingest_key}
    response = config.post(url, headers, json.dumps(body).encode())
    if not 200 <= response.status_code < 300:
        raise RuntimeError(f"outcome POST responded {response.status_code}")


__all__ = ["OutcomeRecorderConfig", "record_outcome_now"]
