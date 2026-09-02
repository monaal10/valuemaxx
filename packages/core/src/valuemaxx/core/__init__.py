"""valuemaxx.core — the typed spine for AI Margin Intelligence.

This package is the single source of truth for every domain type: enums, ids,
the strict pydantic bases, domain event models, rollup helpers, and the
repository ABCs every other package depends on. No other package may redefine a
domain type (enforced by the ``no_type_outside_core`` conformance rule).

The public surface is re-exported explicitly below (no wildcards) so importers
and the JSON-Schema/registry projection have one authoritative list.
"""

from __future__ import annotations

from valuemaxx.core.alias import EntityAlias, EntityKey, resolve_aliases
from valuemaxx.core.allocation import AllocatedLine, AllocatedRollup
from valuemaxx.core.attribution import AttributionCandidate, AttributionResult
from valuemaxx.core.auth import Principal, PrincipalKind
from valuemaxx.core.base import StrictModel, TenantScopedModel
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
from valuemaxx.core.eval import (
    CostEstimate,
    CostGatePhase,
    EvalCandidateDisposition,
    EvalCandidateTrial,
    EvalCase,
    EvalDataset,
    EvalDatasetRepository,
    EvalRecommendation,
    EvalRecommendationRepository,
    ModelCandidate,
    ProviderKeyRef,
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
from valuemaxx.core.ingest_key import IngestKeyRecord
from valuemaxx.core.metrics import MetricDefinition
from valuemaxx.core.optimization import (
    ApplicationMode,
    ApplicationPolicy,
    BaselineCause,
    BaselineStatus,
    CallSiteBaseline,
    CandidateMetrics,
    CandidateStatus,
    ConfigIdentity,
    EvidenceTier,
    ExperimentState,
    FrontierEntry,
    LinterFinding,
    LinterFindingKind,
    MeasurementStaleReason,
    MeasurementSubstrate,
    OptimizationConfig,
    OptimizationConstraints,
    OptimizationControlPolicy,
    OptimizationCycle,
    OptimizationCycleState,
    OptimizationDeployment,
    OptimizationExperiment,
    OptimizationObservation,
    OptimizationTrigger,
    RollbackSignal,
)
from valuemaxx.core.optimization_repositories import (
    BaselineRepository,
    DeploymentRepository,
    ExperimentRepository,
    FindingRepository,
    FrontierRepository,
    OptimizationCycleRepository,
    OptimizationPolicyRepository,
)
from valuemaxx.core.outcome import OutcomeBinding, OutcomeEvent
from valuemaxx.core.pricing import PriceBook, PriceCard
from valuemaxx.core.provenance import ProvenanceLabel
from valuemaxx.core.reconciliation import (
    DriftAlert,
    ProvenanceBreakdown,
    ReconciliationRecord,
)
from valuemaxx.core.repositories import (
    AllocationRepository,
    AttributionResultRepository,
    CostEventRepository,
    OutcomeEventRepository,
    RawRecordRepository,
    ReconciliationRepository,
    ReviewQueue,
    RunRepository,
)
from valuemaxx.core.resolve import resolve_target
from valuemaxx.core.rollup import RollupConfidence, RunCostRollup, compose_label
from valuemaxx.core.run import Run
from valuemaxx.core.safelog import get_logger, redact_secrets
from valuemaxx.core.tokens import TokenVector
from valuemaxx.core.webhook import (
    OutcomesPredicateValidator,
    SignalClassMapper,
    WebhookResult,
)
from valuemaxx.core.wire import (
    BAGGAGE_RUN_ID_KEY,
    INJECTED_RUN_ID_FIELD,
    RunIdInjectionSpec,
)

__all__ = [
    "BAGGAGE_RUN_ID_KEY",
    "INJECTED_RUN_ID_FIELD",
    "AllocatedLine",
    "AllocatedRollup",
    "AllocationRepository",
    "AllocationTier",
    "ApplicationMode",
    "ApplicationPolicy",
    "AtmError",
    "AttemptId",
    "AttributionCandidate",
    "AttributionId",
    "AttributionResult",
    "AttributionResultRepository",
    "BaselineCause",
    "BaselineRepository",
    "BaselineStatus",
    "BindingAmbiguityError",
    "BindingTier",
    "CallSiteBaseline",
    "CandidateMetrics",
    "CandidateStatus",
    "CaptureError",
    "CaptureGranularity",
    "CausalEvidence",
    "Clock",
    "ConfidenceLabel",
    "ConfigIdentity",
    "CorrelationId",
    "CostEstimate",
    "CostEvent",
    "CostEventId",
    "CostEventRepository",
    "CostGatePhase",
    "DeploymentRepository",
    "DriftAlert",
    "Embedder",
    "EntityAlias",
    "EntityKey",
    "EvalCandidateDisposition",
    "EvalCandidateTrial",
    "EvalCase",
    "EvalDataset",
    "EvalDatasetRepository",
    "EvalGrade",
    "EvalRecommendation",
    "EvalRecommendationRepository",
    "EvidenceTier",
    "ExperimentRepository",
    "ExperimentState",
    "FindingRepository",
    "FrontierEntry",
    "FrontierRepository",
    "HonestyInvariantError",
    "IngestKeyRecord",
    "LabelSource",
    "LinterFinding",
    "LinterFindingKind",
    "LlmJudge",
    "MeasurementStaleReason",
    "MeasurementSubstrate",
    "MetricDefinition",
    "ModelCandidate",
    "OptimizationConfig",
    "OptimizationConstraints",
    "OptimizationControlPolicy",
    "OptimizationCycle",
    "OptimizationCycleRepository",
    "OptimizationCycleState",
    "OptimizationDeployment",
    "OptimizationExperiment",
    "OptimizationObservation",
    "OptimizationPolicyRepository",
    "OptimizationTrigger",
    "OutcomeBinding",
    "OutcomeEvent",
    "OutcomeEventId",
    "OutcomeEventRepository",
    "OutcomesPredicateValidator",
    "PriceBook",
    "PriceCard",
    "Principal",
    "PrincipalKind",
    "Provenance",
    "ProvenanceBreakdown",
    "ProvenanceLabel",
    "ProvenanceWarning",
    "ProviderClient",
    "ProviderKeyRef",
    "RawRecordRepository",
    "ReconciliationRecord",
    "ReconciliationRecordId",
    "ReconciliationRepository",
    "ReconciliationState",
    "ReviewQueue",
    "Rng",
    "RollbackSignal",
    "RollupConfidence",
    "Run",
    "RunCostRollup",
    "RunId",
    "RunIdInjectionSpec",
    "RunRepository",
    "SignalClass",
    "SignalClassMapper",
    "StrictModel",
    "TenantId",
    "TenantScopeError",
    "TenantScopedModel",
    "TokenClass",
    "TokenVector",
    "UuidGen",
    "WebhookResult",
    "active_run_id",
    "compose_label",
    "get_logger",
    "redact_secrets",
    "resolve_aliases",
    "resolve_target",
    "run_in_context",
]
