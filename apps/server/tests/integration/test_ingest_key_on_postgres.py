"""An issued ingest key must authenticate against REAL Postgres.

This test exists because of a specific bug, and it is written to fail the way that
bug failed. The ingest-key directory awaited its repository directly on the request
loop, reasoning that routing through the store bridge's portal would serialise
ingest behind everything else the portal was doing.

That reasoning was wrong in a way SQLite cannot reveal: an asyncpg connection
belongs to the loop that created it, and the repository's sessions live on the
portal's loop. Every unit test passed. Every real request returned
``401 ingest key directory unavailable``, which reads exactly like a bad key.

What this file does NOT do is catch that bug. It was written to, and it does not:
a ``TestClient`` serves one request at a time, so the connection is never contended
and the loop mismatch never surfaces — these tests passed with the bug deliberately
reintroduced. The guardrail that does hold the line is structural, and lives in
``tests/conformance/static/rule_portal_bound_repository_access.py``; it was
verified by reintroducing the bug and watching it fail.

What this file is worth is the rest: that an issued key round-trips through the
real app against real Postgres, that an unissued one is refused cleanly rather
than raising, and that revocation takes effect at once.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, cast
from uuid import UUID

import pytest
from _server_helpers import post_json
from fastapi.testclient import TestClient
from valuemaxx.server.app import create_app
from valuemaxx.server.settings import ServerSettings

if TYPE_CHECKING:
    from collections.abc import Iterator

    from valuemaxx.server.store_bridge import StoreBridge

TENANT = str(UUID("00000000-0000-4000-8000-0000000000c1"))
BOOTSTRAP = "bootstrap-key"


@pytest.fixture
def pg_client(server_postgres_url: str) -> Iterator[TestClient]:
    settings = ServerSettings(
        database_url=server_postgres_url,
        ingest_keys={BOOTSTRAP: TENANT},
    )
    with TestClient(create_app(settings)) as client:
        yield client


def test_a_key_issued_through_the_app_authenticates_the_next_request(
    pg_client: TestClient,
) -> None:
    issued = post_json(pg_client, path="/issue_ingest_key", api_key=BOOTSTRAP, body={})
    assert issued.status_code == 200, issued.text
    minted = cast("str", issued.json()["key"])

    # The whole point: this request resolves its tenant through the directory, which
    # means a database read on the request path. Against Postgres that read is where
    # the loop-affinity bug appeared.
    healthcheck = post_json(pg_client, path="/capture_healthcheck", api_key=minted, body={})

    assert healthcheck.status_code == 200, healthcheck.text


def test_an_unissued_key_is_still_refused(pg_client: TestClient) -> None:
    """The directory must return "no" cleanly, not raise — a raise is indistinguishable
    from an outage and fails the request closed for everyone."""
    response = post_json(
        pg_client, path="/capture_healthcheck", api_key="vmx_never_issued", body={}
    )

    assert response.status_code == 401


def test_a_revoked_key_stops_working_immediately(pg_client: TestClient) -> None:
    """There is no grace period on a credential."""
    from valuemaxx.core.ids import TenantId

    issued = post_json(pg_client, path="/issue_ingest_key", api_key=BOOTSTRAP, body={})
    minted = cast("str", issued.json()["key"])
    key_id = cast("str", issued.json()["key_id"])

    from datetime import UTC, datetime

    bridge = cast("StoreBridge", pg_client.app.state.store_bridge)  # type: ignore[attr-defined]
    bridge.portal.call(
        partial(
            bridge.ingest_keys.revoke,
            TenantId(UUID(TENANT)),
            key_id,
            revoked_at=datetime.now(UTC),
        )
    )

    response = post_json(pg_client, path="/capture_healthcheck", api_key=minted, body={})
    assert response.status_code == 401
