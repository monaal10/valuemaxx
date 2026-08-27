"""Migrations run on release, not on every boot.

Two reasons, both measured rather than assumed:

* **Time.** A first migration against a remote Postgres took ~40s, and even a
  no-op ``upgrade_to_head`` against Neon costs ~4s. The Fly health check gives the
  machine 10s of grace, so the machine is killed before it can ever pass — the
  deploy fails, and the failure looks like the app crashing rather than the
  migration being slow.
* **Concurrency.** With more than one machine, every boot races every other boot
  to run the same migration. Alembic has no lock; the loser errors.

So the boot path can be told not to migrate, and the deployment runs them once,
before any machine starts.
"""

from __future__ import annotations

from valuemaxx.server.settings import ServerSettings


def test_migrations_run_on_boot_by_default() -> None:
    """Local development and `valuemaxx up` must keep working with no configuration:
    a SQLite file with no schema is the common first run."""
    assert ServerSettings().run_migrations is True


def test_migrations_can_be_turned_off_for_a_deployment() -> None:
    assert ServerSettings(run_migrations=False).run_migrations is False
