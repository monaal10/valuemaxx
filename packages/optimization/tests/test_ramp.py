"""Progressive ramp gates: a stage advances only when BOTH gates are satisfied."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from valuemaxx.optimization.ramp import next_ramp_percentage, ramp_stage_is_complete

START = datetime(2026, 8, 22, tzinfo=UTC)


def test_the_ramp_walks_one_five_twentyfive_then_full_and_stops() -> None:
    assert next_ramp_percentage(1) == 5
    assert next_ramp_percentage(5) == 25
    assert next_ramp_percentage(25) == 100
    assert next_ramp_percentage(100) is None


def test_a_stage_needs_both_time_and_traffic() -> None:
    assert (
        ramp_stage_is_complete(
            entered_at=START,
            entered_event_count=0,
            min_minutes=60,
            min_requests=100,
            now=START + timedelta(minutes=90),
            event_count=150,
        )
        is True
    )


def test_enough_traffic_but_not_enough_time_does_not_advance() -> None:
    """A busy call site must not rip through every stage before an outcome can land."""
    assert (
        ramp_stage_is_complete(
            entered_at=START,
            entered_event_count=0,
            min_minutes=60,
            min_requests=100,
            now=START + timedelta(minutes=5),
            event_count=100_000,
        )
        is False
    )


def test_enough_time_but_not_enough_traffic_does_not_advance() -> None:
    """A quiet call site must not promote to full traffic on a handful of calls."""
    assert (
        ramp_stage_is_complete(
            entered_at=START,
            entered_event_count=0,
            min_minutes=60,
            min_requests=100,
            now=START + timedelta(days=7),
            event_count=3,
        )
        is False
    )


def test_traffic_is_counted_from_the_stage_start_not_from_zero() -> None:
    """The call site had 500 events before this stage began; only 40 are its own."""
    assert (
        ramp_stage_is_complete(
            entered_at=START,
            entered_event_count=500,
            min_minutes=60,
            min_requests=100,
            now=START + timedelta(hours=2),
            event_count=540,
        )
        is False
    )
