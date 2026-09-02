"""Dominance-based baseline transitions with retained invalidation history."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Final

from valuemaxx.domain.optimization import (
    BaselineStatus,
    ExperimentState,
    MeasurementStaleReason,
    MeasurementSubstrate,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from valuemaxx.domain.optimization import (
        BaselineCause,
        CallSiteBaseline,
        OptimizationExperiment,
    )

_IN_FLIGHT = frozenset({ExperimentState.PENDING, ExperimentState.RUNNING, ExperimentState.HELD})


@dataclass(frozen=True, slots=True)
class RebaselineResult:
    changed: bool
    superseded: CallSiteBaseline | None
    replacement: CallSiteBaseline | None
    experiments: tuple[OptimizationExperiment, ...]


def rebaseline_if_dominant(
    *,
    current: CallSiteBaseline,
    window_shares: Sequence[Mapping[str, Decimal]],
    experiments: Sequence[OptimizationExperiment],
    cause: BaselineCause,
    now: datetime,
    dominance_threshold: Decimal = Decimal("0.5"),
) -> RebaselineResult:
    """Rebaseline only when one different config dominates every supplied window."""
    if not window_shares:
        return RebaselineResult(False, None, None, tuple(experiments))
    winners: list[tuple[str, Decimal]] = []
    for shares in window_shares:
        if not shares:
            return RebaselineResult(False, None, None, tuple(experiments))
        identity, share = max(shares.items(), key=lambda item: (item[1], item[0]))
        if share <= dominance_threshold:
            return RebaselineResult(False, None, None, tuple(experiments))
        winners.append((identity, share))
    identity = winners[0][0]
    if identity == current.config_identity or any(winner != identity for winner, _ in winners):
        return RebaselineResult(False, None, None, tuple(experiments))

    superseded = current.model_copy(update={"status": BaselineStatus.SUPERSEDED})
    material = f"{current.call_site_id}:{identity}:{now.isoformat()}"
    from valuemaxx.domain.optimization import CallSiteBaseline

    replacement = CallSiteBaseline(
        tenant_id=current.tenant_id,
        id=f"baseline-{hashlib.sha256(material.encode()).hexdigest()}",
        call_site_id=current.call_site_id,
        config_identity=identity,
        status=BaselineStatus.BURN_IN,
        dominant_share=min(share for _, share in winners),
        outcome_rate=None,
        cause=cause,
        activated_at=now,
    )
    reason = f"baseline {current.id} superseded by dominant config {identity}"
    updated = tuple(
        experiment.model_copy(
            update={"state": ExperimentState.INVALIDATED, "invalidation_reason": reason}
        )
        if experiment.baseline_id == current.id and experiment.state in _IN_FLIGHT
        else experiment
        for experiment in experiments
    )
    return RebaselineResult(True, superseded, replacement, updated)


__all__ = ["RebaselineResult", "rebaseline_if_dominant"]


# How long a measurement taken against a FLOATING model alias stays valid. Everything
# else that could move the incumbent's result is in the fingerprint; a provider quietly
# repointing an alias is not, and nothing observable announces it. A dated snapshot is
# covered by the fingerprint and expires never.
ALIAS_MEASUREMENT_TTL: Final[timedelta] = timedelta(days=14)

# The inputs each substrate must supply. Required rather than optional: a missing part
# would hash to a perfectly valid-looking fingerprint that simply ignores it, so the
# cache would keep serving a measurement the missing input had already invalidated.
_REQUIRED_PARTS: Final[Mapping[MeasurementSubstrate, frozenset[str]]] = {
    MeasurementSubstrate.CUSTOMER_EVAL: frozenset({"commit_sha", "suite_hash", "runner_version"}),
    MeasurementSubstrate.PROD_REPLAY: frozenset({"case_set_id", "criteria_hash", "judge_version"}),
}


@dataclass(frozen=True, slots=True)
class ReuseDecision:
    """Whether a cached incumbent measurement may stand, and why not if it may not."""

    reuse: bool
    reason: MeasurementStaleReason | None


def measurement_fingerprint(
    *,
    substrate: MeasurementSubstrate,
    config_identity: str,
    model_snapshot: str,
    parts: Mapping[str, str],
) -> str:
    """Hash everything that could change the incumbent's measured result.

    Args:
        substrate: what the measurement was taken on; part of its identity, because one
            substrate's incumbent is not a control for another's gate.
        config_identity: the call site's configuration hash.
        model_snapshot: the exact model served, resolved rather than aliased where the
            provider offers it.
        parts: the substrate's own inputs — exactly the keys it requires, no more.

    Returns:
        A stable 64-character hex digest.

    Raises:
        ValueError: a required part is missing, or an unexpected one was supplied.
    """
    required = _REQUIRED_PARTS[substrate]
    missing = sorted(required - set(parts))
    if missing:
        raise ValueError(f"{substrate.value} fingerprint is missing parts: {', '.join(missing)}")
    unexpected = sorted(set(parts) - required)
    if unexpected:
        raise ValueError(
            f"{substrate.value} fingerprint got unexpected parts: {', '.join(unexpected)}"
        )

    material = "|".join(
        [
            substrate.value,
            config_identity,
            model_snapshot,
            *(f"{k}={parts[k]}" for k in sorted(parts)),
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def reuse_or_remeasure(
    *,
    measured_fingerprint: str,
    measured_at: datetime,
    model_pinned: bool,
    current_fingerprint: str,
    now: datetime,
    alias_ttl: timedelta = ALIAS_MEASUREMENT_TTL,
) -> ReuseDecision:
    """Decide whether a stored incumbent measurement still stands.

    The fingerprint is checked first so the reported reason is the one that actually
    invalidated the measurement, not whichever check happened to run first.
    """
    if measured_fingerprint != current_fingerprint:
        return ReuseDecision(reuse=False, reason=MeasurementStaleReason.FINGERPRINT_CHANGED)
    if not model_pinned and now - measured_at > alias_ttl:
        return ReuseDecision(reuse=False, reason=MeasurementStaleReason.ALIAS_TTL_EXPIRED)
    return ReuseDecision(reuse=True, reason=None)
