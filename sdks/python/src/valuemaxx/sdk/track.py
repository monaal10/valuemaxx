"""``track.run`` — establish the ambient run scope for cost binding (§5.1, H2).

``run`` is the one-liner the host wraps around an agent run. Everything downstream reads
this scope rather than being told: the T1 header stamp lifts the run id onto a proxied
call, the T2 baggage stamp carries it across a service hop, and a recorded outcome takes
its entity keys from here.

Mirrors TypeScript's ``run(runId, { agentName, entityKeys })``. The prior values are
restored on exit (including on exception), so nesting and error paths never leak a stale
scope into the next unit of work.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from valuemaxx.core.context import active_agent_name, active_entity_keys, active_run_id
from valuemaxx.core.ids import RunId

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping


@contextmanager
def run(
    *,
    run_id: str,
    agent_name: str | None = None,
    entity_keys: Mapping[str, str] | None = None,
) -> Generator[RunId]:
    """Bind ``run_id`` as the ambient run for the duration of the ``with`` block.

    Yields the typed :class:`~valuemaxx.core.ids.RunId`. ``agent_name`` and
    ``entity_keys`` join it in scope when given.

    Entity keys are durable business ids this run is about (``{"alt_id": "alt_123"}``).
    A run id groups the calls of ONE unit of work; entity keys let a unit span several,
    and they cannot be backfilled — an outcome recorded without them stays
    unattributable.
    """
    typed = RunId(run_id)
    run_token = active_run_id.set(typed)
    name_token = active_agent_name.set(agent_name)
    keys_token = active_entity_keys.set(dict(entity_keys) if entity_keys is not None else None)
    try:
        yield typed
    finally:
        active_entity_keys.reset(keys_token)
        active_agent_name.reset(name_token)
        active_run_id.reset(run_token)


__all__ = ["run"]
