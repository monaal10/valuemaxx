"""Settings defaults that cost money if they drift.

A default here is not a preference. The continuous optimizer polls Postgres on this
interval for the life of the process, so the value decides whether the database ever
goes idle.
"""

from __future__ import annotations

from valuemaxx.server.settings import ServerSettings


def _settings(**overrides: object) -> ServerSettings:
    """Every field has a default, so overrides are the only thing worth passing."""
    return ServerSettings.model_validate(dict(overrides))


def test_optimization_poll_lets_the_database_scale_to_zero() -> None:
    """The poll runs forever, so a short interval never lets managed Postgres sleep.

    This default was 300 seconds, which is 8,640 queries a day against a database
    nobody is using. Neon bills compute by active time and suspends the project when
    the monthly allowance runs out, so the optimizer was spending the allowance to
    ask a question whose answer almost never changes. The work it triggers is already
    protected by policy cooldowns and a 15% hysteresis band, so polling more often
    buys nothing.
    """
    assert _settings().optimization_check_interval_seconds == 86400.0


def test_a_shorter_interval_is_still_allowed_explicitly() -> None:
    """The default is conservative; a caller who wants faster checks can say so."""
    assert (
        _settings(optimization_check_interval_seconds=60).optimization_check_interval_seconds == 60
    )
