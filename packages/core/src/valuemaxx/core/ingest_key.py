"""The stored half of an ingest key.

The key itself is shown to the user exactly once and never persisted. What is
stored is this record: a hash, the tenant it belongs to, and enough non-secret
material to talk about the key in a UI without being able to reconstruct it.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field
from valuemaxx.core.base import TenantScopedModel


class IngestKeyRecord(TenantScopedModel):
    """One issued ingest key, as stored. Contains no secret material."""

    id: str = Field(min_length=1)
    key_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    """SHA-256 of the full key including its prefix. A fast hash is correct here:
    the key is 190 bits of our own randomness, not a guessable human secret, and
    a deliberate work factor would tax every captured LLM call for nothing."""

    fingerprint: str = Field(min_length=1)
    """A short non-secret handle, safe to render, so two keys can be told apart."""

    created_at: datetime
    revoked_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        """A revoked key is dead; there is no grace period on a credential."""
        return self.revoked_at is None


__all__ = ["IngestKeyRecord"]
