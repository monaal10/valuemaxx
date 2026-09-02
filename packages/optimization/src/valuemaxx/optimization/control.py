"""Evidence aggregation for the continuous optimization coordinator."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import TYPE_CHECKING

from valuemaxx.domain.optimization import OptimizationObservation

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from valuemaxx.core import CostEvent
    from valuemaxx.domain.optimization import OptimizationControlPolicy


def observe_cost_events(
    events: Sequence[CostEvent],
    *,
    policy: OptimizationControlPolicy,
    observed_at: datetime,
) -> OptimizationObservation:
    """Aggregate only the incumbent traffic for the policy's stable call site."""
    selected = tuple(
        event
        for event in events
        if event.call_site_id == policy.call_site_id and event.model == policy.incumbent_model
    )
    known_costs = tuple(event.cost_usd for event in selected if event.cost_usd is not None)
    latencies = sorted(
        float(event.latency_ms) for event in selected if event.latency_ms is not None
    )
    identities = Counter(
        event.config_identity
        for event in selected
        if event.config_identity is not None and not event.config_identity_weak
    )
    baseline = identities.most_common(1)[0][0] if identities else None
    percentile_values = (
        (_quantile(latencies, 0.50), _quantile(latencies, 0.95), _quantile(latencies, 0.99))
        if latencies
        else (None, None, None)
    )

    return OptimizationObservation(
        event_count=len(selected),
        priced_event_count=len(known_costs),
        total_cost_usd=sum(known_costs, start=Decimal(0)) if known_costs else None,
        cost_complete=bool(selected) and len(known_costs) == len(selected),
        latency_sample_count=len(latencies),
        latency_p50_ms=percentile_values[0],
        latency_p95_ms=percentile_values[1],
        latency_p99_ms=percentile_values[2],
        cache_read_tokens=sum(event.tokens.cache_read for event in selected),
        total_input_tokens=sum(event.tokens.total_input for event in selected),
        baseline_config_identity=baseline,
        observed_at=observed_at,
    )


def _quantile(ordered: list[float], quantile: float) -> float:
    if len(ordered) == 1:
        return ordered[0]
    rank = quantile * (len(ordered) - 1)
    low_index = int(rank)
    remainder = rank - low_index
    if remainder == 0:
        return ordered[low_index]
    return ordered[low_index] + remainder * (ordered[low_index + 1] - ordered[low_index])


__all__ = ["observe_cost_events"]
