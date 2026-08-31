"""Domain enums — the closed vocabularies of the typed spine.

Every public enum is a :class:`~enum.StrEnum` (serializes as its string value),
never a loose ``str``. The string values are part of the wire/storage contract
and match the design tables exactly; changing one is a breaking change.

The four system honesty axes are :class:`Provenance`, :class:`BindingTier`,
:class:`SignalClass`, and :class:`CausalEvidence`. :class:`EvalGrade` and
:class:`ReconciliationState` are deliberately *local/display* concepts — they are
NOT honesty axes and must never ride every event (asserted by tests in core and
a G1-EXIT meta-test).
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping


class Provenance(StrEnum):
    """Cost-provenance honesty axis (§3.1) — on every cost number.

    ``manual_reconciled`` is the Bedrock/Vertex/Azure CSV-upload reconciliation
    path (§5.3). An ``estimated`` value must never be rendered as billed.
    """

    MEASURED = "measured"
    ESTIMATED = "estimated"
    ALLOCATED = "allocated"
    PROVIDER_RECONCILED = "provider_reconciled"
    MANUAL_RECONCILED = "manual_reconciled"


class BindingTier(StrEnum):
    """Binding-tier honesty axis (§3.1) — on every outcome->run link.

    ``candidate`` and ``likely`` are advisory and review-queued; they are never
    fed to billing-grade metrics.
    """

    EXACT = "exact"
    DETERMINISTIC = "deterministic"
    CANDIDATE = "candidate"
    LIKELY = "likely"


class SignalClass(StrEnum):
    """Outcome signal-class honesty axis (§3.1) — on every outcome event.

    A successful tool call / HTTP 200 is ``action_attempted`` unless the result
    is authoritative. A confirmed outcome may later flip to ``outcome_retracted``
    (removing it from the cost-per-outcome denominator, §3.1 H8).
    """

    ACTION_ATTEMPTED = "action_attempted"
    OUTCOME_CONFIRMED = "outcome_confirmed"
    OUTCOME_RETRACTED = "outcome_retracted"


class CausalEvidence(StrEnum):
    """Causal-evidence honesty axis (§3.1) — on every outcome->run link.

    Binding tier says how sure we are the outcome came from that run; it says
    nothing about whether the run CAUSED it. ``observational`` is the default and
    the honest label for co-occurrence however exactly it was bound; ``holdout``
    and ``randomized`` are earned only by an experiment that withheld or randomised
    the treatment. A causal claim must never be inferred from a strong tier.
    """

    OBSERVATIONAL = "observational"
    HOLDOUT = "holdout"
    RANDOMIZED = "randomized"


class CaptureGranularity(StrEnum):
    """Whether a CostEvent represents one HTTP attempt or one public call (§5.2)."""

    PER_ATTEMPT = "per_attempt"
    PER_CALL = "per_call"


class ConfidenceLabel(StrEnum):
    """The single composed user-facing confidence label (§3.1)."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    ADVISORY = "advisory"


class AllocationTier(StrEnum):
    """Shared-COGS allocation tiers (§5.4)."""

    DIRECT = "direct"
    SHARED_PROPORTIONAL = "shared_proportional"
    FIXED_OVERHEAD = "fixed_overhead"


class ReconciliationState(StrEnum):
    """A DISPLAY state on aggregates (§5.3a) — NOT a Provenance value, NOT an axis.

    ``provisional`` / ``estimate_only`` describe a query's reconciliation status;
    they never appear in the :class:`Provenance` vocabulary.
    """

    PROVIDER_RECONCILED = "provider_reconciled"
    PROVISIONAL = "provisional"
    ESTIMATE_ONLY = "estimate_only"


class EvalGrade(StrEnum):
    """Local to the eval package (§8) — a per-recommendation label, NOT an axis."""

    RELIABLE = "reliable"
    DIRECTIONAL = "directional"


class LabelSource(StrEnum):
    """Ground-truth rungs, ranked best-to-worst (§8.2)."""

    OUTCOME_LABEL = "outcome_label"
    HUMAN_LABELED = "human_labeled"
    CUSTOMER_EVAL = "customer_eval"
    LLM_JUDGE = "llm_judge"
    REFERENCE = "reference"


# The rungs' relative strength, ranked once here because two callers need the order
# (the weakest-rung rollup in reporting, and the per-case rung of a customer suite) and
# a second copy is a place for them to disagree. Every member MUST appear: the lookup
# is a KeyError on a member added without a rank, which is the intended failure — a
# rung nobody ranked cannot be silently treated as the strongest.
#
# `customer_eval` sits above a judge and below a human label. A customer's exact check
# is ground truth they SPECIFIED, not ground truth anyone OBSERVED: they wrote the rule
# once, and nobody looked at these outputs.
LABEL_SOURCE_STRENGTH: Final[Mapping[LabelSource, int]] = {
    LabelSource.REFERENCE: 0,
    LabelSource.LLM_JUDGE: 1,
    LabelSource.CUSTOMER_EVAL: 2,
    LabelSource.HUMAN_LABELED: 3,
    LabelSource.OUTCOME_LABEL: 4,
}


class TokenClass(StrEnum):
    """The six token classes (§5.2); the 5m/1h cache writes are DISTINCT fields."""

    INPUT_UNCACHED = "input_uncached"
    CACHE_READ = "cache_read"
    CACHE_WRITE_5M = "cache_write_5m"
    CACHE_WRITE_1H = "cache_write_1h"
    OUTPUT = "output"
    REASONING = "reasoning"


__all__ = [
    "AllocationTier",
    "BindingTier",
    "CaptureGranularity",
    "ConfidenceLabel",
    "EvalGrade",
    "LabelSource",
    "Provenance",
    "ReconciliationState",
    "SignalClass",
    "TokenClass",
]
