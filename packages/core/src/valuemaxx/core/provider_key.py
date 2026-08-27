"""The stored half of a customer's LLM provider key.

Held encrypted, and only because a hosted product leaves no alternative: a customer
cannot set an environment variable on our servers, so either we hold their key or
the optimization loop cannot run a candidate model — which is the product.

What is stored is this record. The key material is in ``ciphertext``, sealed under a
master key that lives in the environment and never in the database, so a database
dump on its own decrypts nothing. ``last_four`` exists so a user can tell two of
their keys apart, and is not enough to use.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field
from valuemaxx.core.base import TenantScopedModel


class ProviderCredential(TenantScopedModel):
    """One provider key belonging to one tenant, as stored."""

    id: str = Field(min_length=1)
    provider: str = Field(min_length=1, max_length=32, pattern=r"^[a-z0-9_-]+$")
    """Lowercase provider id, matching the gateway's route names (``openai``,
    ``anthropic``, ``gemini``, ``deepseek``, ``openrouter``). Not an enum: a new
    provider should be a row, not a migration and a release."""

    ciphertext: str = Field(min_length=1)
    nonce: str = Field(min_length=1)

    last_four: str = Field(min_length=1, max_length=4)
    """A hint for the console, never a credential."""

    label: str = Field(default="", max_length=64)
    created_at: datetime
    revoked_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        """A revoked key is dead; there is no grace period on a credential."""
        return self.revoked_at is None


__all__ = ["ProviderCredential"]
