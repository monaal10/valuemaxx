"""Grouping by agent follows the ATTEMPT, not the run that can only hold one label.

The ratchet for the bug where one unit of work spanning two agents reported all of
its spend under a single arbitrary one. Every span upserts the run's `agent_name`, so
the run keeps whichever arrived last; grouping off the run alone turned a phase
breakdown into a coin flip, and nothing surfaced the overwrite.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType
from uuid import uuid4

from valuemaxx.core import CostEvent, ProvenanceLabel, TokenVector
from valuemaxx.core.enums import CaptureGranularity, Provenance
from valuemaxx.core.ids import AttemptId, CostEventId, RunId, TenantId
from valuemaxx.metrics.executor import _cost_group_key
from valuemaxx.metrics.grammar import Dimension

_TENANT = TenantId(uuid4())
_RUN = RunId("chat_abc")


def _event(agent_name: str | None) -> CostEvent:
    return CostEvent(
        tenant_id=_TENANT,
        id=CostEventId(f"ce-{uuid4()}"),
        run_id=_RUN,
        attempt_id=AttemptId(f"at-{uuid4()}"),
        provider="anthropic",
        model="opus",
        tokens=TokenVector(
            input_uncached=10,
            cache_read=0,
            cache_write_5m=0,
            cache_write_1h=0,
            output=5,
            reasoning=0,
        ),
        capture_granularity=CaptureGranularity.PER_ATTEMPT,
        provenance=ProvenanceLabel(provenance=Provenance.MEASURED),
        cost_usd=Decimal("1.00"),
        is_streaming=False,
        partial_recovered=False,
        billing_uncertain_abort=False,
        provenance_warnings=(),
        occurred_at=datetime(2026, 6, 15, tzinfo=UTC),
        agent_name=agent_name,
    )


def _agent_key(event: CostEvent, run_agent: str | None) -> str:
    by_run = MappingProxyType({_RUN: run_agent} if run_agent is not None else {})
    key = _cost_group_key(event, (Dimension.AGENT_NAME.value,), by_run, str(_TENANT))
    return dict(key)[Dimension.AGENT_NAME.value]


def test_two_phases_of_one_run_group_under_their_own_agents() -> None:
    # Both attempts share a run id — one unit of work — and the run row carries
    # whichever agent wrote last. Each attempt must still report its own.
    turns = _event("form-chat")
    capture = _event("complete-submission")
    assert _agent_key(turns, "complete-submission") == "form-chat"
    assert _agent_key(capture, "complete-submission") == "complete-submission"


def test_legacy_span_without_an_attempt_agent_falls_back_to_the_run() -> None:
    assert _agent_key(_event(None), "form-chat") == "form-chat"


def test_no_agent_anywhere_is_unknown_not_empty() -> None:
    assert _agent_key(_event(None), None) == "unknown"
