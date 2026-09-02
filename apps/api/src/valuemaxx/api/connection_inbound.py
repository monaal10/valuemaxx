"""``POST /v1/in/{token}`` — the inbound door a third-party app posts outcomes to.

A fixed transport route, not a capability projection, for the same reason the OTLP
collector is one: the tenant is not established the way every other route establishes
it. Every capability route resolves a tenant from an API key or a session, and a
provider posting a webhook to us has neither. Here the URL token IS the credential and
resolving it is what discovers the tenant.

Three things happen in a fixed order, and the order is the security property:

1. **Resolve** the token to a live connection. A revoked one resolves to nobody.
2. **Verify** the RAW bytes with that provider's own scheme, before anything parses
   them. Stripe signs `timestamp.payload`, not the body, so the verifier is chosen per
   provider rather than shared.
3. **Only then parse**, and hand the body to the same rule engine every other inbound
   outcome goes through.

A connection with no signing secret yet cannot verify anything, so it refuses rather
than accepting unverified deliveries — the customer minted a URL and has not finished
pasting the secret back, and accepting on trust in that window would mean anyone who
learned the URL could write outcomes into their account.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from fastapi import HTTPException, Request
from valuemaxx.outcomes.connections import hash_inbound_token
from valuemaxx.outcomes.inbound_verify import InboundVerificationError, verifier_for

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from datetime import datetime

    from fastapi import FastAPI
    from valuemaxx.domain.connection import ConnectionRecord


class ConnectionResolver(Protocol):
    def __call__(self, token_hash: str) -> Awaitable[ConnectionRecord | None]: ...


class SecretOpener(Protocol):
    def __call__(self, *, ciphertext: str, nonce: str) -> str: ...


class DeliveryHandler(Protocol):
    def __call__(
        self, *, connection: ConnectionRecord, body: bytes, at: datetime
    ) -> Awaitable[str | None]: ...


def mount_connection_inbound_route(
    app: FastAPI,
    *,
    resolve: ConnectionResolver,
    open_secret: SecretOpener,
    handle: DeliveryHandler,
    now: Callable[[], datetime],
) -> None:
    """Mount the per-connection inbound webhook door."""

    async def receive(token: str, request: Request) -> dict[str, object]:
        connection = await resolve(hash_inbound_token(token))
        if connection is None:
            # Deliberately the same 404 a nonexistent token gets. Distinguishing
            # "revoked" from "never existed" tells whoever is probing which one they
            # found, and the URL is a credential.
            raise HTTPException(status_code=404, detail="unknown inbound connection")

        if connection.signing_secret_ciphertext is None or connection.signing_secret_nonce is None:
            raise HTTPException(
                status_code=409,
                detail="this connection has no signing secret yet; finish connecting it",
            )

        raw_body = await request.body()
        secret = open_secret(
            ciphertext=connection.signing_secret_ciphertext,
            nonce=connection.signing_secret_nonce,
        )
        at = now()
        try:
            verifier_for(connection.provider)(
                secret=secret.encode("utf-8"),
                body=raw_body,
                headers=dict(request.headers),
                now=int(at.timestamp()),
            )
        except InboundVerificationError as exc:
            # Reject BEFORE parsing — nothing downstream sees an unverified body.
            raise HTTPException(status_code=401, detail=str(exc)) from exc

        extracted_via = await handle(connection=connection, body=raw_body, at=at)
        return {"accepted": True, "extracted_via": extracted_via}

    app.post("/v1/in/{token}", name="connection_inbound")(receive)


__all__ = ["mount_connection_inbound_route"]
