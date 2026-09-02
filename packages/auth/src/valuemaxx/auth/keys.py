"""Minting and hashing ingest keys.

An ingest key is the credential the gateway and the SDKs present. It is generated
by us from a CSPRNG, so it is not a password and must not be treated like one:

* **Stored as a fast SHA-256 hash.** bcrypt and argon2 exist to make guessing a
  low-entropy human secret expensive. A 190-bit random key cannot be guessed, and
  a deliberate work factor would add latency to every captured LLM call — the one
  place in this system where latency is a product feature.
* **Shown once.** The record contains no secret material, so a database copy
  yields no usable credentials.
"""

from __future__ import annotations

import hashlib
import secrets
from typing import TYPE_CHECKING, NamedTuple

from valuemaxx.domain.ingest_key import IngestKeyRecord

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from valuemaxx.core.ids import TenantId

    NowFn = Callable[[], datetime]

KEY_PREFIX = "vmx_"
"""Prefix on every key. It is part of the credential — it is hashed with the rest
— and it makes a leaked key greppable in logs and repositories, which is how most
leaked credentials are actually found."""

_SECRET_BYTES = 24
"""24 bytes -> 32 url-safe characters -> ~190 bits."""


class MintedKey(NamedTuple):
    """The one moment both halves exist: the key to show, the record to store."""

    key: str
    record: IngestKeyRecord


def hash_ingest_key(key: str) -> str:
    """Hash a presented key for lookup. Never raises — hostile input just misses."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def fingerprint(key: str) -> str:
    """A short, non-secret handle for a key, safe to render in a console."""
    return f"{KEY_PREFIX}…{key[-4:]}" if len(key) >= 4 else f"{KEY_PREFIX}…"


def mint_ingest_key(*, tenant_id: TenantId, now: NowFn) -> MintedKey:
    """Generate a new key and the record that will outlive it.

    The returned ``key`` is the only copy that will ever exist in plaintext. The
    caller must hand it to the user and then let it go.
    """
    key = f"{KEY_PREFIX}{secrets.token_urlsafe(_SECRET_BYTES)}"
    digest = hash_ingest_key(key)
    return MintedKey(
        key=key,
        record=IngestKeyRecord(
            tenant_id=tenant_id,
            # Derived from the hash rather than random: an id that is a function
            # of the credential means a record cannot be silently paired with the
            # wrong hash by a bad migration.
            id=f"ik_{digest[:24]}",
            key_hash=digest,
            fingerprint=fingerprint(key),
            created_at=now(),
        ),
    )


__all__ = ["KEY_PREFIX", "MintedKey", "fingerprint", "hash_ingest_key", "mint_ingest_key"]
