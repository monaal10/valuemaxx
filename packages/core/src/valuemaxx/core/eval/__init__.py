"""valuemaxx.core.eval — eval models + repository ABCs (§8)."""

from __future__ import annotations

from valuemaxx.core.eval.customer_eval import (
    CustomerEvalJob,
    CustomerEvalRunResult,
    EvalArmResult,
    EvalAssertionKind,
    EvalAssertionResult,
    EvalCaseResult,
    EvalJobArm,
    EvalNotEvaluatedReason,
)
from valuemaxx.core.eval.models import (
    CostEstimate,
    CostGatePhase,
    EvalCandidateDisposition,
    EvalCandidateTrial,
    EvalCase,
    EvalDataset,
    EvalRecommendation,
    ModelCandidate,
    ProviderKeyRef,
)
from valuemaxx.core.eval.repositories import (
    EvalDatasetRepository,
    EvalRecommendationRepository,
)

__all__ = [
    "CostEstimate",
    "CostGatePhase",
    "CustomerEvalJob",
    "CustomerEvalRunResult",
    "EvalArmResult",
    "EvalAssertionKind",
    "EvalAssertionResult",
    "EvalCandidateDisposition",
    "EvalCandidateTrial",
    "EvalCase",
    "EvalCaseResult",
    "EvalDataset",
    "EvalDatasetRepository",
    "EvalJobArm",
    "EvalNotEvaluatedReason",
    "EvalRecommendation",
    "EvalRecommendationRepository",
    "ModelCandidate",
    "ProviderKeyRef",
]
