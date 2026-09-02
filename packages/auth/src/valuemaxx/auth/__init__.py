"""Resolving an authenticated principal from a session or an ingest key.

The domain type (:class:`~valuemaxx.domain.auth.Principal`) lives in ``core`` like every
other domain type; this package holds only the mechanics of earning one.
"""

from __future__ import annotations

from valuemaxx.auth.keys import (
    KEY_PREFIX,
    MintedKey,
    fingerprint,
    hash_ingest_key,
    mint_ingest_key,
)
from valuemaxx.auth.neon import NeonAuthSessionVerifier, SessionRow
from valuemaxx.auth.port import SessionVerifier

__all__ = [
    "KEY_PREFIX",
    "MintedKey",
    "NeonAuthSessionVerifier",
    "SessionRow",
    "SessionVerifier",
    "fingerprint",
    "hash_ingest_key",
    "mint_ingest_key",
]
