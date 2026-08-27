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
import time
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


def _start_postgres():  # noqa: ANN202 — a testcontainers container, untyped upstream
    """Start a Postgres container, retrying the Ryuk startup race.

    testcontainers launches a reaper container (``testcontainers/ryuk``) the first
    time it creates anything, and then immediately asks Docker for that reaper's
    port mapping. On a cold daemon the mapping is not published yet and the whole
    fixture dies with

        ConnectionError: Port mapping for container <ryuk id> and port 8080
        is not available

    The tell is the port: 8080 is Ryuk's, not Postgres's. It only bites when Ryuk
    has to be created, which is why the first run after an idle period failed and
    an immediate re-run always passed — and why it read like a flake in our own
    code rather than a race in the harness.
    """
    from testcontainers.postgres import (  # pyright: ignore[reportMissingTypeStubs]
        PostgresContainer,
    )

    last: Exception | None = None
    # Five attempts with a widening gap. Three was enough for an idle daemon and not
    # for a busy one — running the suite straight after a few image builds still
    # lost the race, which is precisely what CI does.
    for attempt in range(5):
        container = PostgresContainer("postgres:16", driver="asyncpg")
        try:
            container.start()
        except Exception as exc:
            last = exc
            time.sleep(2.0 * (attempt + 1))
            continue
        return container
    assert last is not None
    raise last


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
    container = _start_postgres()
    try:
        url = container.get_connection_url()
        assert isinstance(url, str)
        yield url
    finally:
        container.stop()
