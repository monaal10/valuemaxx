"""The gateway's inline cost must survive the core's provenance rules.

The inline-cost path labelled OpenRouter's billed figure ``provider_reconciled``. That
value is reserved: ``ProvenanceLabel`` requires a ``reconciliation_record_id`` with it,
because "reconciled" means matched against a separate billing record. There is no such
record here, so the backend rejected every one of those spans with a 422 and the
attempt was lost entirely -- tokens, latency and all.

It stayed hidden because ``read_inline_cost`` only fires when the response carries
``usage.cost``, which OpenRouter omits unless asked. The moment the gateway started
asking, every OpenRouter span began failing ingest.

``measured`` is the honest label: the provider reported the cost in the same response
as the tokens, so it is measured from an authoritative source rather than computed off
a price card (``estimated``) or matched to a billing export (``*_reconciled``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from valuemaxx.capture.observation import AttemptObservation
from valuemaxx.capture.otlp import semconv
from valuemaxx.capture.otlp.otlp_ingest import span_to_cost_event
from valuemaxx.core.enums import Provenance
from valuemaxx.core.ids import TenantId
from valuemaxx.core.tokens import TokenVector
from valuemaxx.gateway.headers import read_intent
from valuemaxx.gateway.report import build_span_attributes

if TYPE_CHECKING:
    from collections.abc import Mapping


class _Clock:
    """The Clock protocol wants .now(), not a bare callable."""

    def now(self) -> datetime:
        return datetime(2026, 9, 18, tzinfo=UTC)


def _attributes(inline_cost: float | None) -> Mapping[str, object]:
    intent = read_intent({"x-vmx-key": "vmx_a"}, mint_id=lambda: "run_minted")
    observation = AttemptObservation(
        provider="openrouter",
        model="openai/gpt-4.1-mini",
        tokens=TokenVector(
            input_uncached=12,
            cache_read=0,
            cache_write_5m=0,
            cache_write_1h=0,
            output=7,
            reasoning=0,
        ),
        is_streaming=False,
        partial_recovered=False,
    )
    return build_span_attributes(
        intent, observation, attempt_id="a1", latency_ms=10, inline_cost_usd=inline_cost
    )


def test_an_inline_cost_is_measured_not_reconciled() -> None:
    assert _attributes(3.6e-05)[semconv.AI_MARGIN_PROVENANCE] == Provenance.MEASURED.value


def test_a_span_carrying_an_inline_cost_is_actually_ingestable() -> None:
    """The regression test that matters: the backend must accept it.

    ProvenanceLabel is constructed inside span_to_cost_event, so this is the exact
    validation that was returning 422 in production.
    """
    event = span_to_cost_event(
        _attributes(3.6e-05),
        tenant_id=TenantId(UUID("00000000-0000-4000-8000-000000000001")),
        pricebook=None,
        clock=_Clock(),
    )
    assert event.cost_usd is not None
    assert float(event.cost_usd) == 3.6e-05
    assert event.provenance.provenance is Provenance.MEASURED
    assert event.provenance.reconciliation_record_id is None
