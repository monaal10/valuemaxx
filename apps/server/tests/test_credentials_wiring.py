"""The credential capabilities, wired into the running app.

Everything below the assembly is tested in its own package; what this file exercises
is the composition — that the routes exist, that they are scoped to the caller's own
tenant, and that a key saved through the API can then be resolved for a run.

The last one is the point of the whole feature. A key that saves and lists but never
resolves would look like it worked and then leave the optimization loop unable to
call anything.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from uuid import UUID, uuid4

import pytest
from _server_helpers import post_json, post_json_anonymous
from fastapi.testclient import TestClient
from valuemaxx.auth.secrets import generate_master_key
from valuemaxx.server.app import create_app
from valuemaxx.server.settings import ServerSettings

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import httpx
    from valuemaxx.server.provider_keys import StoredKeyResolver

TENANT = str(UUID("00000000-0000-4000-8000-0000000000f1"))
OTHER = str(UUID("00000000-0000-4000-8000-0000000000f2"))
KEY = "test-ingest-key"
OTHER_KEY = "other-ingest-key"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = ServerSettings(
        database_url=f"sqlite+aiosqlite:///{tmp_path}/credentials.db",
        ingest_keys={KEY: TENANT, OTHER_KEY: OTHER},
        secrets_key=generate_master_key(),
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _save(client: TestClient, key: str, provider: str, secret: str) -> httpx.Response:
    return post_json(
        client,
        path="/save_provider_key",
        api_key=key,
        body={"provider": provider, "key": secret},
    )


def test_a_saved_key_comes_back_as_a_hint_and_never_as_a_key(client: TestClient) -> None:
    response = _save(client, KEY, "anthropic", "sk-ant-api03-REALKEY")

    assert response.status_code == 200, response.text
    assert "REALKEY" not in response.text
    assert response.json()["last_four"] == "LKEY"


def test_listing_shows_the_key_without_revealing_it(client: TestClient) -> None:
    _save(client, KEY, "anthropic", "sk-ant-api03-REALKEY")

    response = post_json(client, path="/list_provider_keys", api_key=KEY, body={})

    assert "REALKEY" not in response.text
    assert "ciphertext" not in response.text
    keys = response.json()["keys"]
    assert [(k["provider"], k["is_active"]) for k in keys] == [("anthropic", True)]


def test_one_tenant_never_sees_anothers_keys(client: TestClient) -> None:
    """The body cannot claim a tenant: the projection overrides it from the key."""
    _save(client, KEY, "anthropic", "sk-ant-api03-MINE")

    response = post_json(
        client, path="/list_provider_keys", api_key=OTHER_KEY, body={"tenant_id": TENANT}
    )

    assert response.json()["keys"] == []


def test_a_saved_key_can_actually_be_resolved_for_a_run(client: TestClient) -> None:
    """The point of the feature. Saving a key that never resolves would look like
    success and leave the optimization loop unable to call anything."""
    from valuemaxx.core.ids import TenantId
    from valuemaxx.domain.eval.models import ProviderKeyRef
    from valuemaxx.server.provider_keys import stored_key_ref

    _save(client, KEY, "anthropic", "sk-ant-api03-REALKEY")
    resolver = cast("StoredKeyResolver", client.app.state.provider_key_resolver)  # type: ignore[attr-defined]

    resolved = resolver.resolve(
        ProviderKeyRef(
            provider="anthropic", secret_ref=stored_key_ref(TenantId(UUID(TENANT)), "anthropic")
        )
    )

    assert resolved == "sk-ant-api03-REALKEY"


def test_revoking_stops_it_resolving(client: TestClient) -> None:
    from valuemaxx.core.ids import TenantId
    from valuemaxx.domain.eval.models import ProviderKeyRef
    from valuemaxx.server.provider_keys import stored_key_ref

    _save(client, KEY, "anthropic", "sk-ant-api03-REALKEY")
    post_json(client, path="/revoke_provider_key", api_key=KEY, body={"provider": "anthropic"})
    resolver = cast("StoredKeyResolver", client.app.state.provider_key_resolver)  # type: ignore[attr-defined]

    with pytest.raises(KeyError):
        resolver.resolve(
            ProviderKeyRef(
                provider="anthropic", secret_ref=stored_key_ref(TenantId(UUID(TENANT)), "anthropic")
            )
        )


def test_saving_a_key_requires_authentication(client: TestClient) -> None:
    response = post_json_anonymous(
        client,
        path="/save_provider_key",
        body={"provider": "anthropic", "key": "sk-ant-api03-REALKEY"},
    )

    assert response.status_code == 401


def test_an_issued_ingest_key_authenticates_the_next_request(client: TestClient) -> None:
    """Onboarding mints a key and immediately tells the user to send traffic with
    it. This is the round trip that makes that instruction true."""
    issued = post_json(client, path="/issue_ingest_key", api_key=KEY, body={})
    assert issued.status_code == 200, issued.text
    minted = issued.json()["key"]

    listed = post_json(client, path="/list_provider_keys", api_key=minted, body={})

    assert listed.status_code == 200


def test_an_unknown_key_is_still_refused(client: TestClient) -> None:
    response = post_json(client, path="/list_provider_keys", api_key=f"vmx_{uuid4().hex}", body={})

    assert response.status_code == 401
