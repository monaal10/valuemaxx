"""SDK — ``track.run`` sets and resets the ambient run_id (§5.1, H2).

The capture transport patch reads ``active_run_id`` off the contextvar; ``track.run``
is the one-liner the host uses to establish a run, so every LLM call inside the
``with`` block binds to it, and the prior value is restored on exit.
"""

from __future__ import annotations

import pytest
from valuemaxx.core.context import active_run_id
from valuemaxx.core.ids import RunId
from valuemaxx.sdk import track


def test_track_run_sets_active_run_id() -> None:
    """test_track_run_sets_active_run_id: inside the block the contextvar is the run id."""
    assert active_run_id.get() is None
    with track.run(run_id="run-abc"):
        assert active_run_id.get() == RunId("run-abc")
    # restored on exit
    assert active_run_id.get() is None


def test_track_run_restores_prior_run_id() -> None:
    """test_track_run_restores_prior_run_id: nesting restores the outer run id."""
    with track.run(run_id="outer"):
        assert active_run_id.get() == RunId("outer")
        with track.run(run_id="inner"):
            assert active_run_id.get() == RunId("inner")
        assert active_run_id.get() == RunId("outer")


def _raise_in_run() -> None:
    with track.run(run_id="run-x"):
        raise ValueError("host error")


def test_track_run_resets_even_on_exception() -> None:
    """test_track_run_resets_even_on_exception: the contextvar is restored if the body raises."""
    with pytest.raises(ValueError, match="host error"):
        _raise_in_run()
    assert active_run_id.get() is None


def test_run_binds_agent_name_and_entity_keys() -> None:
    """test_run_binds_agent_name_and_entity_keys: parity with TypeScript's RunOptions.

    TS `run(id, { agentName, entityKeys })` has always bound all three. Python bound only
    the run id, so an outcome recorded from Python could never carry the entity keys that
    let one unit of work span several runs.
    """
    from valuemaxx.core.context import active_agent_name, active_entity_keys

    with track.run(run_id="r1", agent_name="screener", entity_keys={"alt_id": "alt_9"}):
        assert active_agent_name.get() == "screener"
        assert active_entity_keys.get() == {"alt_id": "alt_9"}
    assert active_agent_name.get() is None
    assert active_entity_keys.get() is None


def test_run_restores_outer_scope_on_exception() -> None:
    """test_run_restores_outer_scope_on_exception: nesting never leaks a stale scope."""
    from valuemaxx.core.context import active_entity_keys

    with track.run(run_id="outer", entity_keys={"alt_id": "outer"}):

        def _inner_that_raises() -> None:
            with track.run(run_id="inner", entity_keys={"alt_id": "inner"}):
                raise ValueError("boom")

        with pytest.raises(ValueError, match="boom"):
            _inner_that_raises()
        assert active_entity_keys.get() == {"alt_id": "outer"}
