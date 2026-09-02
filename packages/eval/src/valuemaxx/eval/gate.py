"""Deciding what a customer's own eval suite says about a candidate.

The second gate. Prod replay asks "does the candidate hold up on your real traffic";
this asks "does it still pass the tests you wrote". A candidate must clear both, because
they answer different questions and neither substitutes for the other.

Three rules carry the honesty here, and each exists because the obvious alternative
quietly lies:

* **A non-result is never a pass.** A timed-out suite, a red incumbent, a harness we
  could not parse — none of those say anything about the candidate, so ``passed`` is
  ``None`` rather than either boolean. The loop then withholds the recommendation
  instead of applying an unverified config.
* **A non-result is never a failing candidate either.** A flaky runner must not read as
  "the cheaper model broke it", or ordinary infrastructure noise would silently block
  every saving a team could make.
* **Comparison is non-inferiority, not equality.** An eval suite is a sample, so
  demanding the candidate match the incumbent exactly would reject on noise alone. The
  margin is how much worse the customer is willing to be, stated up front.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from typing import TYPE_CHECKING

from valuemaxx.domain.eval import EvalGateOutcome

if TYPE_CHECKING:
    from valuemaxx.domain.eval import CustomerEvalRunResult, EvalArmResult

_INCUMBENT = "incumbent"
_CANDIDATE = "candidate"


def _rate(arm: EvalArmResult, paired: frozenset[str]) -> Decimal:
    compared = [case for case in arm.cases if case.case_id in paired]
    if not compared:
        return Decimal(0)
    rate = Decimal(sum(1 for case in compared if case.passed)) / Decimal(len(compared))
    return rate.quantize(Decimal("0.0001"), rounding=ROUND_HALF_EVEN)


def decide_eval_gate(
    result: CustomerEvalRunResult,
    *,
    margin: Decimal = Decimal("0.05"),
    arms_verified: bool = False,
) -> EvalGateOutcome:
    """Decide whether the customer's suite clears ``result``'s candidate.

    Args:
        result: the paired run, or a stated non-result.
        margin: how far below the incumbent's pass rate the candidate may sit and still
            clear. Zero demands the candidate be at least as good on every measured case.
        arms_verified: whether the gateway confirmed both arms were actually served.

    Returns:
        The verdict, with ``passed=None`` whenever no comparison was possible.
    """
    if not result.decided:
        reason = result.not_evaluated.value if result.not_evaluated is not None else "unknown"
        return EvalGateOutcome(evaluated=False, passed=None, reason=reason)

    paired = result.paired_case_ids
    arms = {arm.variant: arm for arm in result.arms}
    incumbent = arms.get(_INCUMBENT)
    candidate = arms.get(_CANDIDATE)
    if incumbent is None or candidate is None:
        # A run whose arms are not the two we compare is not a comparison we can read.
        return EvalGateOutcome(
            evaluated=False,
            passed=None,
            reason="missing_incumbent_or_candidate_arm",
            paired_cases=len(paired),
        )

    incumbent_rate = _rate(incumbent, paired)
    candidate_rate = _rate(candidate, paired)

    if incumbent_rate == 0:
        # The suite is red on the config the customer is already running, so it is
        # measuring something other than the candidate. Not the candidate's fault.
        return EvalGateOutcome(
            evaluated=False,
            passed=None,
            reason="incumbent_suite_red",
            paired_cases=len(paired),
            incumbent_pass_rate=incumbent_rate,
            candidate_pass_rate=candidate_rate,
            arms_verified=arms_verified,
        )

    passed = candidate_rate >= incumbent_rate - margin
    return EvalGateOutcome(
        evaluated=True,
        passed=passed,
        reason="within_margin" if passed else "below_margin",
        paired_cases=len(paired),
        incumbent_pass_rate=incumbent_rate,
        candidate_pass_rate=candidate_rate,
        arms_verified=arms_verified,
    )


__all__ = ["EvalGateOutcome", "decide_eval_gate"]
