"""Reusing a measured incumbent, and knowing exactly when you may not."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from valuemaxx.domain.optimization import MeasurementStaleReason, MeasurementSubstrate
from valuemaxx.optimization.baseline import (
    ALIAS_MEASUREMENT_TTL,
    measurement_fingerprint,
    reuse_or_remeasure,
)

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_CONFIG = "a" * 64

_EVAL_PARTS = {
    "commit_sha": "c" * 40,
    "suite_hash": "s" * 64,
    "runner_version": "1",
}
_REPLAY_PARTS = {
    "case_set_id": "cs_1",
    "criteria_hash": "h" * 64,
    "judge_version": "2",
}


def _fingerprint(**over: object) -> str:
    kwargs: dict[str, object] = {
        "substrate": MeasurementSubstrate.CUSTOMER_EVAL,
        "config_identity": _CONFIG,
        "model_snapshot": "claude-opus-4-6-20260101",
        "parts": _EVAL_PARTS,
    }
    kwargs.update(over)
    return measurement_fingerprint(**kwargs)  # type: ignore[arg-type]


def test_the_same_inputs_give_the_same_fingerprint() -> None:
    assert _fingerprint() == _fingerprint()
    # Part ORDER is not an input; the same facts must hash the same.
    assert _fingerprint(parts=dict(reversed(list(_EVAL_PARTS.items())))) == _fingerprint()


def test_every_input_moves_the_fingerprint() -> None:
    """Anything that could change the incumbent's result must invalidate the cache."""
    base = _fingerprint()
    assert _fingerprint(config_identity="b" * 64) != base
    assert _fingerprint(model_snapshot="claude-opus-4-6-20260202") != base
    for key in _EVAL_PARTS:
        assert _fingerprint(parts={**_EVAL_PARTS, key: "changed"}) != base


def test_a_substrate_never_reuses_another_substrate_s_measurement() -> None:
    """Replaying production traffic and running their suite measure different things."""
    assert (
        _fingerprint(substrate=MeasurementSubstrate.PROD_REPLAY, parts=_REPLAY_PARTS)
        != _fingerprint()
    )


def test_a_substrate_must_supply_its_own_parts() -> None:
    """A missing part would silently hash to a fingerprint that ignores it."""
    with pytest.raises(ValueError, match="commit_sha"):
        _fingerprint(parts={"suite_hash": "s" * 64, "runner_version": "1"})
    with pytest.raises(ValueError, match="unexpected"):
        _fingerprint(parts={**_EVAL_PARTS, "something_else": "x"})


def test_an_unchanged_pinned_measurement_is_reused_indefinitely() -> None:
    """A dated snapshot cannot change under us, so age alone proves nothing."""
    decision = reuse_or_remeasure(
        measured_fingerprint=_fingerprint(),
        measured_at=_NOW - timedelta(days=400),
        model_pinned=True,
        current_fingerprint=_fingerprint(),
        now=_NOW,
    )
    assert decision.reuse is True
    assert decision.reason is None


def test_a_changed_fingerprint_is_remeasured() -> None:
    decision = reuse_or_remeasure(
        measured_fingerprint=_fingerprint(),
        measured_at=_NOW,
        model_pinned=True,
        current_fingerprint=_fingerprint(config_identity="b" * 64),
        now=_NOW,
    )
    assert decision.reuse is False
    assert decision.reason is MeasurementStaleReason.FINGERPRINT_CHANGED


def test_a_floating_alias_expires_even_when_nothing_observable_changed() -> None:
    """`gpt-5-mini` in November is not `gpt-5-mini` in January, and nothing tells us.

    This is the one input that is not hashable, so a TTL is the only defence - not
    caution for its own sake.
    """
    fresh = reuse_or_remeasure(
        measured_fingerprint=_fingerprint(),
        measured_at=_NOW - ALIAS_MEASUREMENT_TTL + timedelta(minutes=1),
        model_pinned=False,
        current_fingerprint=_fingerprint(),
        now=_NOW,
    )
    assert fresh.reuse is True

    stale = reuse_or_remeasure(
        measured_fingerprint=_fingerprint(),
        measured_at=_NOW - ALIAS_MEASUREMENT_TTL - timedelta(minutes=1),
        model_pinned=False,
        current_fingerprint=_fingerprint(),
        now=_NOW,
    )
    assert stale.reuse is False
    assert stale.reason is MeasurementStaleReason.ALIAS_TTL_EXPIRED


def test_a_changed_fingerprint_outranks_a_still_fresh_alias() -> None:
    """Report the reason that actually invalidated it, not the one checked first."""
    decision = reuse_or_remeasure(
        measured_fingerprint=_fingerprint(),
        measured_at=_NOW,
        model_pinned=False,
        current_fingerprint=_fingerprint(model_snapshot="other"),
        now=_NOW,
    )
    assert decision.reason is MeasurementStaleReason.FINGERPRINT_CHANGED


def test_customer_evals_are_an_opt_in_addition_never_a_replacement() -> None:
    """prod_replay is not a setting.

    A system that has never looked at the customer's real traffic has no business
    recommending a change to it, so the policy carries a boolean for the EXTRA gate
    rather than a three-way substrate choice that could switch replay off.
    """
    from valuemaxx.domain.optimization import OptimizationControlPolicy

    fields = OptimizationControlPolicy.model_fields
    assert "customer_evals_enabled" in fields
    assert fields["customer_evals_enabled"].default is False
    assert "substrate" not in fields
