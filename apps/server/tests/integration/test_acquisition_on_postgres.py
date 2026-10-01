"""Real HTTP projection and Postgres first-write persistence across tenants."""

from __future__ import annotations

import asyncio
from uuid import UUID

from _server_helpers import post_json
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from valuemaxx.server.app import create_app
from valuemaxx.server.settings import ServerSettings

TENANT = "00000000-0000-4000-8000-0000000000a1"
OTHER = "00000000-0000-4000-8000-0000000000a2"


def test_campaign_receipt_roundtrips_on_real_postgres(server_postgres_url: str) -> None:
    settings = ServerSettings(
        database_url=server_postgres_url, ingest_keys={"campaign-a": TENANT, "campaign-b": OTHER}
    )
    with TestClient(create_app(settings)) as client:
        for key, source in [
            ("campaign-a", "x"),
            ("campaign-a", "seo"),
            ("campaign-b", "producthunt"),
        ]:
            response = post_json(
                client,
                path="/record_acquisition",
                api_key=key,
                body={
                    "expected_organization_id": TENANT if key == "campaign-a" else OTHER,
                    "source": source,
                    "campaign": "test-guide",
                },
            )
            assert response.status_code == 200, response.text

    async def read() -> list[tuple[str, str]]:
        engine = create_async_engine(server_postgres_url)
        try:
            async with engine.connect() as connection:
                result = await connection.execute(
                    text(
                        "SELECT tenant_id, source FROM valuemaxx_acquisition "
                        "WHERE tenant_id IN (:a, :b) ORDER BY tenant_id"
                    ),
                    {"a": UUID(TENANT), "b": UUID(OTHER)},
                )
                return [(str(row[0]), str(row[1])) for row in result.all()]
        finally:
            await engine.dispose()

    assert asyncio.run(read()) == [(TENANT, "x"), (OTHER, "producthunt")]
