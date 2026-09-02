"""Gates that decide when a progressive rollout may take its next step.

Both gates must hold. Time alone lets a quiet call site reach full traffic on a
handful of calls; traffic alone lets a busy one clear every stage in minutes, long
before a delayed outcome could report a regression.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from valuemaxx.domain.optimization import RAMP_STAGES

if TYPE_CHECKING:
    from datetime import datetime


def next_ramp_percentage(current: int) -> int | None:
    """Return the stage after ``current``, or ``None`` at full traffic."""
    if current not in RAMP_STAGES:
        raise ValueError(f"{current!r} is not a ramp stage")
    index = RAMP_STAGES.index(current)
    if index + 1 >= len(RAMP_STAGES):
        return None
    return RAMP_STAGES[index + 1]


def ramp_stage_is_complete(
    *,
    entered_at: datetime,
    entered_event_count: int,
    min_minutes: int,
    min_requests: int,
    now: datetime,
    event_count: int,
) -> bool:
    """Report whether the current stage has served its time AND its traffic."""
    elapsed_minutes = (now - entered_at).total_seconds() / 60
    seen = event_count - entered_event_count
    return elapsed_minutes >= min_minutes and seen >= min_requests
