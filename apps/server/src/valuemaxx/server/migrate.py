"""``python -m valuemaxx.server.migrate`` — apply migrations, then exit.

The deployment's release step. Running migrations here rather than on every boot
keeps a slow first migration from outliving a health check's grace period, and
means one process applies them rather than every machine racing every other one.

Exits non-zero on failure, so a deploy that cannot migrate does not proceed to
start machines against a schema that is not there.
"""

from __future__ import annotations

import sys

from valuemaxx.server.settings import ServerSettings
from valuemaxx.store.engine import normalize_database_url
from valuemaxx.store.migrations_api import upgrade_to_head


def main() -> int:
    """Apply every outstanding migration. Returns a process exit code."""
    settings = ServerSettings()
    url, _connect_args = normalize_database_url(settings.database_url)
    try:
        upgrade_to_head(url)
    except Exception as exc:
        print(f"valuemaxx: migration failed: {exc}", file=sys.stderr, flush=True)
        return 1
    print("valuemaxx: migrations applied", flush=True)
    return 0


if __name__ == "__main__":  # pragma: no cover - process entrypoint
    raise SystemExit(main())
