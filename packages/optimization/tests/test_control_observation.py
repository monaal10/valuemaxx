from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from valuemaxx.core import (
    AttemptId,
    CaptureGranularity,
    CostEvent,
    CostEventId,
    Provenance,
    RunId,
    TenantId,
)
from valuemaxx.core.provenance import ProvenanceLabel
from valuemaxx.core.tokens import TokenVector
from valuemaxx.domain import ProviderKeyRef
from valuemaxx.domain.optimization import ApplicationMode, OptimizationControlPolicy
from valuemaxx.optimization.control import observe_cost_events

TENANT = TenantId(UUID("44444444-4444-4444-4444-444444444444"))
NOW = datetime(2026, 8, 27, tzinfo=UTC)


def _policy() -> OptimizationControlPolicy:
    return OptimizationControlPolicy(
        tenant_id=TENANT,
        id="form",
        call_site_id="agent.form",
        incumbent_model="deepseek-v4-pro",
        enabled=True,
        mode=ApplicationMode.APPROVE,
        provider_key_refs=(ProviderKeyRef(provider="deepseek", secret_ref="DEEPSEEK_API_KEY"),),
        minimum_new_calls=3,
        cooldown_hours=24,
        max_latency_factor=Decimal("1.05"),
        max_candidates=3,
        updated_at=NOW,
    )


def _event(
    index: int,
    *,
    model: str = "deepseek-v4-pro",
    call_site_id: str = "agent.form",
    cost: Decimal | None = Decimal("0.001"),
    latency_ms: int | None = 20,
    identity: str | None = "a" * 64,
    weak: bool = False,
) -> CostEvent:
    return CostEvent(
        tenant_id=TENANT,
        id=CostEventId(f"cost-{index}"),
        run_id=RunId(f"run-{index}"),
        attempt_id=AttemptId(f"attempt-{index}"),
        provider="deepseek",
        model=model,
        tokens=TokenVector(
            input_uncached=80,
            cache_read=20,
            cache_write_5m=0,
            cache_write_1h=0,
            output=10,
            reasoning=0,
        ),
        capture_granularity=CaptureGranularity.PER_ATTEMPT,
        provenance=ProvenanceLabel(provenance=Provenance.MEASURED),
        cost_usd=cost,
        is_streaming=False,
        partial_recovered=False,
        billing_uncertain_abort=False,
        provenance_warnings=(),
        occurred_at=NOW,
        latency_ms=latency_ms,
        call_site_id=call_site_id,
        system_hash=None if identity is None else "b" * 64,
        tools_hash=None if identity is None else "c" * 64,
        params_hash=None if identity is None else "d" * 64,
        config_identity=identity,
        config_identity_weak=weak,
    )


def test_observation_filters_to_incumbent_call_site_and_reports_all_telemetry() -> None:
    events = (
        _event(1, latency_ms=10),
        _event(2, latency_ms=20),
        _event(3, latency_ms=30, cost=None, identity="e" * 64),
        _event(4, model="deepseek-v4-flash"),
        _event(5, call_site_id="other"),
    )

    observed = observe_cost_events(events, policy=_policy(), observed_at=NOW)

    assert observed.event_count == 3
    assert observed.priced_event_count == 2
    assert observed.total_cost_usd == Decimal("0.002")
    assert observed.cost_complete is False
    assert observed.latency_sample_count == 3
    assert observed.latency_p50_ms == 20
    assert observed.latency_p95_ms == 29
    assert observed.latency_p99_ms == 29.8
    assert observed.cache_read_tokens == 60
    assert observed.total_input_tokens == 300
    assert observed.baseline_config_identity == "a" * 64


def test_observation_does_not_promote_weak_identity_to_baseline() -> None:
    observed = observe_cost_events(
        (_event(1, identity="a" * 64, weak=True),),
        policy=_policy(),
        observed_at=NOW,
    )

    assert observed.baseline_config_identity is None
