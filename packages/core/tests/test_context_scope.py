"""Ambient run scope carries what an outcome needs, not just the run id.

TypeScript's `run()` has always bound agent name and entity keys alongside the run id;
Python bound only the run id, so a Python-recorded outcome could never carry the entity
keys that let one unit of work span several runs. Those cannot be backfilled — history
recorded without them stays unattributable — so the gap was silent and permanent.
"""

from __future__ import annotations

from valuemaxx.core.context import active_agent_name, active_entity_keys, active_run_id


def test_entity_keys_default_to_absent() -> None:
    """test_entity_keys_default_to_absent: no scope means no keys, never an empty claim."""
    assert active_entity_keys.get() is None


def test_agent_name_defaults_to_absent() -> None:
    """test_agent_name_defaults_to_absent: an unnamed agent is unknown, not ""."""
    assert active_agent_name.get() is None


def test_scope_values_are_independent() -> None:
    """test_scope_values_are_independent: each var resets without disturbing the others."""
    run_token = active_run_id.set(None)
    keys_token = active_entity_keys.set({"alt_id": "alt_1"})
    try:
        assert active_entity_keys.get() == {"alt_id": "alt_1"}
        assert active_run_id.get() is None
    finally:
        active_entity_keys.reset(keys_token)
        active_run_id.reset(run_token)
    assert active_entity_keys.get() is None
