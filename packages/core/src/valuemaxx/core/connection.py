"""The stored half of a connection to a third-party app.

A connection is how an outcome recorded in someone else's system reaches us. It holds
no OAuth token and no provider credential: the inbound URL we mint IS the credential,
and only its hash is stored, exactly as an ingest key is.

`status` is deliberately not a claim we can make on our own. Minting a URL proves
nothing about whether the customer finished pasting it into their provider, so a
connection stays `pending` until a verified event actually arrives on it.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field, model_validator
from valuemaxx.core.base import TenantScopedModel


class ConnectionStatus(StrEnum):
    """Lifecycle of one inbound connection."""

    PENDING = "pending"
    ACTIVE = "active"
    REVOKED = "revoked"


class ConnectionRecord(TenantScopedModel):
    """One connection to a third-party app, as stored. Contains no secret material."""

    id: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    status: ConnectionStatus
    inbound_token_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    """SHA-256 of the inbound token. A fast hash is right for the same reason it is
    right for an ingest key: this is our own randomness, not a guessable secret, and
    every inbound webhook resolves its tenant through it."""

    fingerprint: str = Field(min_length=1)
    """A short non-secret handle so two connections can be told apart in a UI."""

    label: str = ""
    created_by: str = Field(min_length=1)
    created_at: datetime
    first_event_at: datetime | None = None
    revoked_at: datetime | None = None

    @property
    def is_receiving(self) -> bool:
        """Whether outcomes can actually arrive on this connection right now."""
        return self.status is ConnectionStatus.ACTIVE and self.revoked_at is None

    @model_validator(mode="after")
    def _active_means_something_arrived(self) -> ConnectionRecord:
        if self.status is ConnectionStatus.ACTIVE and self.first_event_at is None:
            raise ValueError("an active connection must have received a verified event")
        if self.status is ConnectionStatus.REVOKED and self.revoked_at is None:
            raise ValueError("a revoked connection must record when it was revoked")
        return self


__all__ = ["ConnectionRecord", "ConnectionStatus"]
