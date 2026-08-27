"""Integration fixtures — the runnable app against a REAL Postgres.

The unit suite runs on SQLite, and there is one class of bug SQLite cannot show:
an asyncpg connection is bound to the event loop that created it, so a repository
reached from the wrong loop fails with ``cannot perform operation: another
operation is in progress``. On SQLite the same code is fine.

That is not hypothetical. The ingest-key directory shipped exactly that mistake —
every unit test passed, and every request against Postgres 401'd.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator


def _docker_available() -> tuple[bool, str]:
    binary = shutil.which("docker")
    if binary is None:
        return False, "docker is not on PATH"
    try:
        probe = subprocess.run([binary, "info"], capture_output=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"docker info failed: {exc}"
    return (True, "") if probe.returncode == 0 else (False, "docker daemon is not reachable")


_DOCKER_OK, _DOCKER_REASON = _docker_available()


@pytest.fixture(scope="session")
def server_postgres_url() -> Iterator[str]:
    """A real Postgres URL — an already-running instance, or a fresh container.

    Mirrors the store package's fixture: ``VALUEMAXX_TEST_PG_URL`` wins so these can
    run without Docker, and every dependent test SKIPS rather than erroring when
    neither is available.
    """
    explicit = os.environ.get("VALUEMAXX_TEST_PG_URL")
    if explicit:
        yield explicit
        return
    if not _DOCKER_OK:
        pytest.skip(f"real-Postgres integration needs Docker; {_DOCKER_REASON}")
    from testcontainers.postgres import (  # pyright: ignore[reportMissingTypeStubs]
        PostgresContainer,
    )

    with PostgresContainer("postgres:16", driver="asyncpg") as container:
        url = container.get_connection_url()
        assert isinstance(url, str)
        yield url
