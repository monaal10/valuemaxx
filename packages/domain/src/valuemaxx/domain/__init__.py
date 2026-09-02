"""valuemaxx.domain — the backend's own model. Never published.

Repositories, the binding cascade's results, optimization state, allocation,
reconciliation and rollup: types with exactly one implementer, as opposed to the
cross-party contract in :mod:`valuemaxx.core`.

The split exists because ``core`` was both at once, so publishing the SDK published the
whole backend vocabulary — 1,050 lines a customer cannot use and a competitor would
enjoy, including the optimization state machine and the application ramp schedule.

The dependency runs ONE WAY: this package imports ``valuemaxx.core``, and ``core`` never
imports this one. That is what makes the boundary structural rather than a packaging
decision someone has to remember.
"""

from __future__ import annotations

from valuemaxx.domain.alias import (
    EntityAlias,
    EntityKey,
    resolve_aliases,
)
from valuemaxx.domain.allocation import (
    AllocatedLine,
    AllocatedRollup,
)
from valuemaxx.domain.attribution import (
    AttributionCandidate,
    AttributionResult,
)
from valuemaxx.domain.auth import (
    Principal,
    PrincipalKind,
)
from valuemaxx.domain.eval import (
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
from valuemaxx.domain.ingest_key import IngestKeyRecord
from valuemaxx.domain.metrics import MetricDefinition
from valuemaxx.domain.optimization import (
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
from valuemaxx.domain.optimization_repositories import (
    BaselineRepository,
    DeploymentRepository,
    ExperimentRepository,
    FindingRepository,
    FrontierRepository,
    OptimizationCycleRepository,
    OptimizationPolicyRepository,
)
from valuemaxx.domain.outcome import (
    OutcomeBinding,
    OutcomeEvent,
)
from valuemaxx.domain.reconciliation import (
    DriftAlert,
    ProvenanceBreakdown,
    ReconciliationRecord,
)
from valuemaxx.domain.repositories import (
    AllocationRepository,
    AttributionResultRepository,
    OutcomeEventRepository,
    ReconciliationRepository,
    ReviewQueue,
)
from valuemaxx.domain.rollup import (
    RollupConfidence,
    RunCostRollup,
    compose_label,
)
from valuemaxx.domain.webhook import (
    OutcomesPredicateValidator,
    SignalClassMapper,
    WebhookResult,
)

__all__ = [
    "AllocatedLine",
    "AllocatedRollup",
    "AllocationRepository",
    "ApplicationMode",
    "ApplicationPolicy",
    "AttributionCandidate",
    "AttributionResult",
    "AttributionResultRepository",
    "BaselineCause",
    "BaselineRepository",
    "BaselineStatus",
    "CallSiteBaseline",
    "CandidateMetrics",
    "CandidateStatus",
    "ConfigIdentity",
    "CostEstimate",
    "CostGatePhase",
    "DeploymentRepository",
    "DriftAlert",
    "EntityAlias",
    "EntityKey",
    "EvalCandidateDisposition",
    "EvalCandidateTrial",
    "EvalCase",
    "EvalDataset",
    "EvalDatasetRepository",
    "EvalRecommendation",
    "EvalRecommendationRepository",
    "EvidenceTier",
    "ExperimentRepository",
    "ExperimentState",
    "FindingRepository",
    "FrontierEntry",
    "FrontierRepository",
    "IngestKeyRecord",
    "LinterFinding",
    "LinterFindingKind",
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
    "OutcomeEventRepository",
    "OutcomesPredicateValidator",
    "Principal",
    "PrincipalKind",
    "ProvenanceBreakdown",
    "ProviderKeyRef",
    "ReconciliationRecord",
    "ReconciliationRepository",
    "ReviewQueue",
    "RollbackSignal",
    "RollupConfidence",
    "RunCostRollup",
    "SignalClassMapper",
    "WebhookResult",
    "compose_label",
    "resolve_aliases",
]
