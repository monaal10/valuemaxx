"""A key saved in Settings is the key an experiment would spend.

Every piece of this was tested on its own and the chain was never run end to end,
so nothing noticed that no production code produced a `vmx://` ref at all —
`stored_key_ref` was called only from tests, and a customer's saved key was
unreachable. The feature stored credentials and never used them.

This joins the two halves: save through the API, configure a policy asking for the
stored key, and resolve the policy's ref back to the plaintext the customer typed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from uuid import UUID

import pytest
from _server_helpers import post_json
from fastapi.testclient import TestClient
from valuemaxx.auth.secrets import generate_master_key
from valuemaxx.domain.eval.models import ProviderKeyRef
from valuemaxx.optimization.capabilities import STORED_SECRET_REF
from valuemaxx.server.app import create_app
from valuemaxx.server.settings import ServerSettings

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from valuemaxx.server.provider_keys import StoredKeyResolver

TENANT = str(UUID("00000000-0000-4000-8000-0000000000e1"))
OTHER = str(UUID("00000000-0000-4000-8000-0000000000e2"))
KEY = "chain-key"
OTHER_KEY = "other-chain-key"


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = ServerSettings(
        database_url=f"sqlite+aiosqlite:///{tmp_path}/chain.db",
        ingest_keys={KEY: TENANT, OTHER_KEY: OTHER},
        secrets_key=generate_master_key(),
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _resolver(client: TestClient) -> StoredKeyResolver:
    return cast("StoredKeyResolver", client.app.state.provider_key_resolver)  # type: ignore[attr-defined]


def test_a_saved_key_is_what_a_policy_would_spend(client: TestClient) -> None:
    post_json(
        client,
        path="/save_provider_key",
        api_key=KEY,
        body={"provider": "anthropic", "key": "sk-ant-THE-REAL-ONE"},
    )

    configured = post_json(
        client,
        path="/configure_continuous_optimization",
        api_key=KEY,
        body={
            "call_site_id": "cs_reply",
            "incumbent_model": "claude-sonnet-4-5-20250929",
            "provider_key_refs": [{"provider": "anthropic", "secret_ref": STORED_SECRET_REF}],
        },
    )
    assert configured.status_code == 200, configured.text

    status = post_json(
        client,
        path="/get_continuous_optimization_status",
        api_key=KEY,
        body={"call_site_id": "cs_reply"},
    ).json()
    ref = status["policy"]["provider_key_refs"][0]["secret_ref"]
    # The sentinel was expanded server-side against the authenticated tenant.
    assert ref == f"vmx://{TENANT}/anthropic"

    resolved = _resolver(client).resolve(ProviderKeyRef(provider="anthropic", secret_ref=ref))
    assert resolved == "sk-ant-THE-REAL-ONE"


def test_a_policy_cannot_name_another_tenants_key(client: TestClient) -> None:
    """The one that matters. Writing someone else's tenant into a policy would bill
    their provider account for your experiments."""
    response = post_json(
        client,
        path="/configure_continuous_optimization",
        api_key=KEY,
        body={
            "call_site_id": "cs_reply",
            "incumbent_model": "claude-sonnet-4-5-20250929",
            "provider_key_refs": [
                {"provider": "anthropic", "secret_ref": f"vmx://{OTHER}/anthropic"}
            ],
        },
    )

    # 422, not 500: the caller sent a bad field, and the message says which.
    assert response.status_code == 422
    assert "never taken from the request" in response.text


def test_the_stored_key_is_the_callers_own_even_with_the_same_sentinel(
    client: TestClient,
) -> None:
    """Two tenants send the identical request body and each reaches only its own key."""
    post_json(
        client,
        path="/save_provider_key",
        api_key=KEY,
        body={"provider": "anthropic", "key": "sk-ant-MINE"},
    )
    post_json(
        client,
        path="/save_provider_key",
        api_key=OTHER_KEY,
        body={"provider": "anthropic", "key": "sk-ant-THEIRS"},
    )

    resolver = _resolver(client)
    mine = resolver.resolve(
        ProviderKeyRef(provider="anthropic", secret_ref=f"vmx://{TENANT}/anthropic")
    )
    theirs = resolver.resolve(
        ProviderKeyRef(provider="anthropic", secret_ref=f"vmx://{OTHER}/anthropic")
    )

    assert (mine, theirs) == ("sk-ant-MINE", "sk-ant-THEIRS")
