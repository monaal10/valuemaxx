"""Minting the inbound URL a customer pastes into their provider.

The URL is the credential. There is no OAuth token here and nothing to refresh: a
provider that can POST to this URL, with a signature we can verify, is the connection.

The token is minted, hashed and stored exactly as an ingest key is, for the same
reasons — it is our own CSPRNG output rather than a human secret, so a fast hash is
correct, and only the hash is persisted so a database copy yields no usable URL.

The URL deliberately encodes nothing but the token. A customer pastes it into a
third-party settings page that their whole company can read, so it must not carry a
tenant id, an account name, or anything else that identifies them.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import TYPE_CHECKING, NamedTuple

from valuemaxx.domain.connection import ConnectionRecord, ConnectionStatus

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from valuemaxx.core.ids import TenantId

    NowFn = Callable[[], datetime]

INBOUND_PREFIX = "whk_"
"""Prefix on every inbound token, hashed with the rest. It makes a leaked URL
greppable in logs and in the provider settings pages these get pasted into."""

INBOUND_PATH = "/v1/in"

_SECRET_BYTES = 24
"""24 bytes -> 32 url-safe characters -> ~190 bits."""


class MintedConnection(NamedTuple):
    """The one moment both halves exist: the token to show, the record to store."""

    token: str
    record: ConnectionRecord


def hash_inbound_token(token: str) -> str:
    """Hash a presented token for lookup. Never raises — hostile input just misses."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def inbound_url(origin: str, token: str) -> str:
    """Build the URL the customer pastes into their provider's webhook settings."""
    return f"{origin.rstrip('/')}{INBOUND_PATH}/{token}"


def mint_connection(
    *,
    tenant_id: TenantId,
    provider: str,
    created_by: str,
    now: NowFn,
    label: str = "",
) -> MintedConnection:
    """Generate an inbound token and the record that will outlive it.

    The connection starts PENDING. Minting a URL proves only that we made one; it says
    nothing about whether the customer finished pasting it into their provider, and
    reporting a connection as live before anything has arrived on it is the same class
    of lie as reporting capture healthy before the first span.
    """
    token = f"{INBOUND_PREFIX}{secrets.token_urlsafe(_SECRET_BYTES)}"
    digest = hash_inbound_token(token)
    return MintedConnection(
        token=token,
        record=ConnectionRecord(
            tenant_id=tenant_id,
            # Derived from the hash, so a bad migration cannot silently pair a record
            # with someone else's token.
            id=f"conn_{digest[:24]}",
            provider=provider,
            status=ConnectionStatus.PENDING,
            inbound_token_hash=digest,
            fingerprint=f"{INBOUND_PREFIX}…{token[-4:]}",
            label=label,
            created_by=created_by,
            created_at=now(),
        ),
    )


__all__ = [
    "INBOUND_PATH",
    "INBOUND_PREFIX",
    "MintedConnection",
    "hash_inbound_token",
    "inbound_url",
    "mint_connection",
]
