"""valuemaxx.core — the typed spine for AI Margin Intelligence.

This package is the CONTRACT: the vocabulary a producer and a consumer must agree on
— ids, the token vector, the cost event, pricing, provenance, the wire constants. It has
four implementers (both SDKs, the gateway, the backend) and it is published.

The backend's own model — repositories, the binding cascade's results, optimization
state, allocation, reconciliation, rollup — is :mod:`valuemaxx.domain`, which is never
published. The direction is one-way: ``domain`` imports ``core``, never the reverse, so
a backend type cannot reach a published artifact. Enforced by the
``contract_does_not_import_domain`` conformance rule.

The public surface is re-exported explicitly below (no wildcards) so importers
and the JSON-Schema/registry projection have one authoritative list.
"""

from __future__ import annotations

from valuemaxx.core.base import (
    StrictModel,
    TenantScopedModel,
)
from valuemaxx.core.context import (
    Clock,
    Embedder,
    LlmJudge,
    ProviderClient,
    Rng,
    UuidGen,
    active_run_id,
    run_in_context,
)
from valuemaxx.core.cost import CostEvent
from valuemaxx.core.enums import (
    AllocationTier,
    BindingTier,
    CaptureGranularity,
    CausalEvidence,
    ConfidenceLabel,
    EvalGrade,
    LabelSource,
    Provenance,
    ReconciliationState,
    SignalClass,
    TokenClass,
)
from valuemaxx.core.errors import (
    AtmError,
    BindingAmbiguityError,
    CaptureError,
    HonestyInvariantError,
    ProvenanceWarning,
    TenantScopeError,
)
from valuemaxx.core.ids import (
    AttemptId,
    AttributionId,
    CorrelationId,
    CostEventId,
    OutcomeEventId,
    ReconciliationRecordId,
    RunId,
    TenantId,
)
from valuemaxx.core.managed_key import MANAGED_PROVIDER_KEY, is_managed_placeholder
from valuemaxx.core.pricing import (
    PriceBook,
    PriceCard,
)
from valuemaxx.core.provenance import ProvenanceLabel
from valuemaxx.core.repositories import (
    CostEventRepository,
    RawRecordRepository,
    RunRepository,
)
from valuemaxx.core.resolve import resolve_target
from valuemaxx.core.run import Run
from valuemaxx.core.safelog import (
    get_logger,
    redact_secrets,
)
from valuemaxx.core.tokens import TokenVector
from valuemaxx.core.wire import (
    BAGGAGE_RUN_ID_KEY,
    INJECTED_RUN_ID_FIELD,
    RunIdInjectionSpec,
)

__all__ = [
    "BAGGAGE_RUN_ID_KEY",
    "INJECTED_RUN_ID_FIELD",
    "MANAGED_PROVIDER_KEY",
    "AllocationTier",
    "AtmError",
    "AttemptId",
    "AttributionId",
    "BindingAmbiguityError",
    "BindingTier",
    "CaptureError",
    "CaptureGranularity",
    "CausalEvidence",
    "Clock",
    "ConfidenceLabel",
    "CorrelationId",
    "CostEvent",
    "CostEventId",
    "CostEventRepository",
    "Embedder",
    "EvalGrade",
    "HonestyInvariantError",
    "LabelSource",
    "LlmJudge",
    "OutcomeEventId",
    "PriceBook",
    "PriceCard",
    "Provenance",
    "ProvenanceLabel",
    "ProvenanceWarning",
    "ProviderClient",
    "RawRecordRepository",
    "ReconciliationRecordId",
    "ReconciliationState",
    "Rng",
    "Run",
    "RunId",
    "RunIdInjectionSpec",
    "RunRepository",
    "SignalClass",
    "StrictModel",
    "TenantId",
    "TenantScopeError",
    "TenantScopedModel",
    "TokenClass",
    "TokenVector",
    "UuidGen",
    "active_run_id",
    "get_logger",
    "is_managed_placeholder",
    "redact_secrets",
    "resolve_target",
    "run_in_context",
]
