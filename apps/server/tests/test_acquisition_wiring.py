"""Recorded campaign provenance is tenant scoped, immutable and never a signup."""

from pathlib import Path

from _server_helpers import post_json, post_json_anonymous
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from valuemaxx.server.app import create_app
from valuemaxx.server.settings import ServerSettings

TENANT = "00000000-0000-4000-8000-0000000000f1"
OTHER = "00000000-0000-4000-8000-0000000000f2"


def test_authenticated_first_write_survives_replay_and_cannot_target_another_tenant(
    tmp_path: Path,
) -> None:
    path = tmp_path / "acquisition.db"
    settings = ServerSettings(
        database_url=f"sqlite+aiosqlite:///{path}", ingest_keys={"test-a": TENANT, "test-b": OTHER}
    )
    with TestClient(create_app(settings)) as client:
        first = post_json(
            client,
            path="/record_acquisition",
            api_key="test-a",
            body={
                "tenant_id": OTHER,
                "expected_organization_id": TENANT,
                "source": "x",
                "campaign": "guide-1",
            },
        )
        assert first.status_code == 200, first.text
        replay = post_json(
            client,
            path="/record_acquisition",
            api_key="test-a",
            body={
                "expected_organization_id": TENANT,
                "source": "producthunt",
                "campaign": "rewrite",
            },
        )
        assert replay.status_code == 200
        assert (
            post_json_anonymous(
                client, path="/record_acquisition", body={"source": "x"}
            ).status_code
            == 401
        )
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT tenant_id, source, campaign, received_at FROM valuemaxx_acquisition")
        ).all()
    assert len(rows) == 1
    assert str(rows[0][0]).replace("-", "") == TENANT.replace("-", "")
    assert rows[0][1:3] == ("x", "guide-1")
    assert rows[0][3] is not None
    engine.dispose()


def test_private_or_unbounded_campaign_data_is_rejected(tmp_path: Path) -> None:
    settings = ServerSettings(
        database_url=f"sqlite+aiosqlite:///{tmp_path}/invalid.db", ingest_keys={"test-a": TENANT}
    )
    with TestClient(create_app(settings)) as client:
        for body in (
            {"source": "arbitrary"},
            {"source": "x", "campaign": "email@example.com"},
            {"source": "x", "url": "https://example.com/?token=private"},
        ):
            response = post_json(
                client,
                path="/record_acquisition",
                api_key="test-a",
                body={"expected_organization_id": TENANT, **body},
            )
            assert response.status_code == 422


def test_changed_active_tenant_rejects_pending_receipt_without_writing(tmp_path: Path) -> None:
    """A second tab changes auth tenant after JS checked; body cannot select it."""
    path = tmp_path / "race.db"
    settings = ServerSettings(
        database_url=f"sqlite+aiosqlite:///{path}", ingest_keys={"test-a": TENANT, "test-b": OTHER}
    )
    body = {"source": "x", "expected_organization_id": TENANT, "tenant_id": TENANT}
    with TestClient(create_app(settings)) as client:
        mismatch = post_json(client, path="/record_acquisition", api_key="test-b", body=body)
        assert mismatch.status_code == 422
        retry = post_json(client, path="/record_acquisition", api_key="test-a", body=body)
        assert retry.status_code == 200, retry.text
    engine = create_engine(f"sqlite:///{path}")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT tenant_id FROM valuemaxx_acquisition")).all()
    assert [str(r[0]).replace("-", "") for r in rows] == [TENANT.replace("-", "")]
    engine.dispose()
