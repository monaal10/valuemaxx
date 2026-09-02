"""ATTR — `list_recent_outcomes`, the evidence behind a cost-per-outcome figure.

Every figure the console shows is an aggregate, and the question a number nobody
believes provokes is "which events are these?". The capability answers it from
what an outcome already carries — when it happened, the run it bound to, what it
was worth, and at which tier — so nothing here is inferred and nothing new is
stored.

It also reports WHY the ones that did not count did not: an outcome with no run
id at all is a different fix from one that matched only weakly, and a single
"unmatched" total tells a caller neither.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from _attribution_helpers import (
    TENANT_A,
    InMemoryReviewQueue,
    InMemoryRunRepository,
    utc,
)
from typing_extensions import override
from valuemaxx.attribution import register
from valuemaxx.attribution.capabilities import (
    AttributionRuntime,
    ListRecentOutcomesInput,
    ListRecentOutcomesOutput,
    bind_runtime,
)
from valuemaxx.capabilities import Mode, Registry, Surface
from valuemaxx.core import (
    BindingTier,
    OutcomeBinding,
    OutcomeEvent,
    OutcomeEventId,
    OutcomeEventRepository,
    RunId,
    SignalClass,
    TenantId,
)

_NOW = utc(2026, 1, 10, 12, 0)


class InMemoryOutcomeRepo(OutcomeEventRepository):
    """Only the reads this capability makes; the rest raise if ever called."""

    def __init__(self, events: list[OutcomeEvent]) -> None:
        self._events = events

    @override
    def upsert(self, tenant_id: TenantId, event: OutcomeEvent) -> None:  # pragma: no cover
        raise NotImplementedError

    @override
    def get(self, tenant_id: TenantId, outcome_id: OutcomeEventId) -> OutcomeEvent | None:
        return next((e for e in self._events if e.id == outcome_id), None)

    @override
    def retract(self, tenant_id: TenantId, outcome_id: OutcomeEventId) -> None:  # pragma: no cover
        raise NotImplementedError

    @override
    def list_unbound(self, tenant_id: TenantId) -> list[OutcomeEvent]:  # pragma: no cover
        return [e for e in self._events if e.binding.run_id is None]

    @override
    def list_in_window(
        self, tenant_id: TenantId, start: datetime, end: datetime
    ) -> list[OutcomeEvent]:
        return [
            e for e in self._events if e.tenant_id == tenant_id and start <= e.occurred_at < end
        ]


def _event(
    ident: str,
    *,
    minutes_ago: int,
    run: str | None,
    tier: BindingTier | None,
    value: str | None = "129.00",
    name: str = "ticket_resolved",
) -> OutcomeEvent:
    return OutcomeEvent(
        tenant_id=TENANT_A,
        id=OutcomeEventId(ident),
        name=name,
        signal_class=SignalClass.OUTCOME_CONFIRMED,
        value=None if value is None else Decimal(value),
        occurred_at=_NOW - timedelta(minutes=minutes_ago),
        binding=OutcomeBinding(
            run_id=None if run is None else RunId(run),
            tier=tier,
            bound_by="t3_webhook_echo" if run else None,
        ),
        entity_keys=frozenset(),
        correlation_id=None,
        source="stripe",
        raw={},
    )


EVENTS = [
    _event("o1", minutes_ago=2, run="r1", tier=BindingTier.EXACT),
    _event("o2", minutes_ago=9, run="r2", tier=BindingTier.DETERMINISTIC),
    _event("o3", minutes_ago=30, run=None, tier=None, value=None),
    _event("o4", minutes_ago=61, run="r4", tier=BindingTier.CANDIDATE),
    _event("o5", minutes_ago=120, run="r5", tier=BindingTier.EXACT, name="deal_won"),
]


def _registry_with(events: list[OutcomeEvent]) -> Registry:
    registry = Registry()
    register(registry)
    bind_runtime(
        registry,
        AttributionRuntime(
            run_repo=InMemoryRunRepository(),
            review_queue=InMemoryReviewQueue(),
            entity_window=timedelta(hours=1),
            outcome_repo=InMemoryOutcomeRepo(events),
        ),
    )
    return registry


def _run(
    registry: Registry, *, name: str | None = None, limit: int = 20
) -> ListRecentOutcomesOutput:
    cap = next(s for s in registry.all() if s.name == "list_recent_outcomes")
    result = cap.handler(
        ListRecentOutcomesInput(tenant_id=str(TENANT_A), now=_NOW, name=name, limit=limit)
    )
    assert isinstance(result, ListRecentOutcomesOutput)
    return result


def test_it_is_registered_on_every_read_surface() -> None:
    registry = _registry_with(EVENTS)
    cap = next(s for s in registry.all() if s.name == "list_recent_outcomes")
    assert cap.mode is Mode.REQUEST_RESPONSE
    assert Surface.API in cap.surfaces
    assert Surface.MCP in cap.surfaces


def test_newest_first_so_the_top_row_is_the_last_thing_that_happened() -> None:
    rows = _run(_registry_with(EVENTS)).events
    assert [r.outcome_id for r in rows] == ["o1", "o2", "o3", "o4", "o5"]


def test_each_row_carries_what_the_event_itself_recorded() -> None:
    first = _run(_registry_with(EVENTS)).events[0]
    assert first.run_id == "r1"
    assert first.value == Decimal("129.00")
    assert first.tier == "exact"
    assert first.source == "stripe"
    assert first.occurred_at == _NOW - timedelta(minutes=2)


def test_one_outcome_narrows_to_that_outcome() -> None:
    rows = _run(_registry_with(EVENTS), name="deal_won").events
    assert [r.outcome_id for r in rows] == ["o5"]


def test_a_limit_takes_the_newest_not_an_arbitrary_slice() -> None:
    rows = _run(_registry_with(EVENTS), limit=2).events
    assert [r.outcome_id for r in rows] == ["o1", "o2"]


def test_it_says_why_each_uncounted_outcome_did_not_count() -> None:
    """A single unmatched total tells a caller nothing about how to fix it."""
    result = _run(_registry_with(EVENTS))
    reasons = {r.reason: r.count for r in result.not_counted}
    assert reasons == {"no run id on the request": 1, "matched, but not at billing grade": 1}
    assert result.counted == 3
    assert result.not_counted_total == 2


def test_an_empty_window_is_a_real_answer_not_an_error() -> None:
    result = _run(_registry_with([]))
    assert result.events == ()
    assert result.counted == 0
    assert result.not_counted == ()


def test_it_refuses_to_run_before_the_app_wires_a_repository() -> None:
    registry = Registry()
    register(registry)
    bind_runtime(
        registry,
        AttributionRuntime(
            run_repo=InMemoryRunRepository(),
            review_queue=InMemoryReviewQueue(),
            entity_window=timedelta(hours=1),
        ),
    )
    with pytest.raises(Exception, match="outcome repository"):
        _run(registry)
