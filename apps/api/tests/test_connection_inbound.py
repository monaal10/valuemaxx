"""POST /v1/in/{token} — resolve, verify, then parse. In that order."""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from valuemaxx.api.connection_inbound import mount_connection_inbound_route
from valuemaxx.core import TenantId
from valuemaxx.domain.connection import ConnectionRecord, ConnectionStatus
from valuemaxx.outcomes.connections import hash_inbound_token

if TYPE_CHECKING:
    from collections.abc import Mapping

    import httpx

AT = datetime(2026, 8, 29, 12, 0, tzinfo=UTC)
TOKEN = "whk_realtoken"
SECRET = "whsec_test"
BODY = b'{"type":"invoice.paid"}'


def _connection(*, provider: str = "stripe", sealed: bool = True) -> ConnectionRecord:
    return ConnectionRecord(
        tenant_id=TenantId(uuid4()),
        id="conn_1",
        provider=provider,
        status=ConnectionStatus.PENDING,
        inbound_token_hash=hash_inbound_token(TOKEN),
        fingerprint="whk_…oken",
        signing_secret_ciphertext="sealed" if sealed else None,
        signing_secret_nonce="nonce" if sealed else None,
        created_by="user-1",
        created_at=AT,
    )


def _client(connection: ConnectionRecord | None, seen: list[bytes]) -> TestClient:
    app = FastAPI()

    async def resolve(token_hash: str) -> ConnectionRecord | None:
        if connection is None or token_hash != connection.inbound_token_hash:
            return None
        return connection

    async def handle(*, connection: ConnectionRecord, body: bytes, at: datetime) -> str | None:
        del connection, at
        seen.append(body)
        return "t3_webhook_echo"

    mount_connection_inbound_route(
        app,
        resolve=resolve,
        open_secret=lambda *, ciphertext, nonce: SECRET,  # type: ignore[misc]
        handle=handle,
        now=lambda: AT,
    )
    return TestClient(app)


def _post(
    client: TestClient, *, token: str = TOKEN, headers: Mapping[str, str] | None = None
) -> httpx.Response:
    """TestClient's `post` is untyped under strict pyright; the cast lives here once."""
    return cast("httpx.Client", client).post(
        f"/v1/in/{token}", content=BODY, headers=dict(headers or {})
    )


def _stripe_sig(body: bytes = BODY, ts: int | None = None) -> str:
    stamp = ts if ts is not None else int(AT.timestamp())
    mac = hmac.new(SECRET.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={mac}"


def test_a_verified_delivery_reaches_the_rule_engine() -> None:
    seen: list[bytes] = []
    resp = _post(_client(_connection(), seen), headers={"stripe-signature": _stripe_sig()})
    assert resp.status_code == 200
    assert resp.json()["extracted_via"] == "t3_webhook_echo"
    assert seen == [BODY]


def test_a_bad_signature_never_reaches_the_rule_engine() -> None:
    """Verification is not a check the handler does; it is a gate before it."""
    seen: list[bytes] = []
    resp = _post(_client(_connection(), seen), headers={"stripe-signature": "t=1,v1=deadbeef"})
    assert resp.status_code == 401
    assert seen == []


def test_an_unknown_token_is_a_404_and_parses_nothing() -> None:
    seen: list[bytes] = []
    resp = _post(_client(_connection(), seen), token="whk_wrong")
    assert resp.status_code == 404
    assert seen == []


def test_a_revoked_connection_is_indistinguishable_from_an_unknown_one() -> None:
    """The URL is a credential; saying 'revoked' tells a prober what they found."""
    seen: list[bytes] = []
    resp = _post(_client(None, seen))
    assert resp.status_code == 404
    assert resp.json()["detail"] == "unknown inbound connection"


def test_a_connection_with_no_secret_yet_refuses_rather_than_trusting() -> None:
    """Anyone who learned the URL could otherwise write outcomes into the account."""
    seen: list[bytes] = []
    resp = _post(_client(_connection(sealed=False), seen))
    assert resp.status_code == 409
    assert seen == []


@pytest.mark.parametrize("provider", ["stripe", "zendesk"])
def test_the_verifier_follows_the_connection_provider(provider: str) -> None:
    """A shared body-HMAC would accept Zendesk and reject every real Stripe delivery."""
    seen: list[bytes] = []
    body_mac = hmac.new(SECRET.encode(), BODY, hashlib.sha256).hexdigest()
    headers = (
        {"stripe-signature": _stripe_sig()}
        if provider == "stripe"
        else {"x-vmx-signature": body_mac}
    )
    resp = _post(_client(_connection(provider=provider), seen), headers=headers)
    assert resp.status_code == 200
    assert seen == [BODY]
