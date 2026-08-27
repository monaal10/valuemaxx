"""Minting and verifying ingest keys.

An ingest key is what the gateway and the SDKs present. It is not a password: it
is high-entropy random material we generated, so the rules differ from password
storage in ways that matter.

We store a SHA-256 hash, never the key. We use a fast hash deliberately — bcrypt
or argon2 exist to make *guessing a low-entropy human secret* expensive, and a
192-bit random key cannot be guessed. Paying a deliberate work factor on every
single captured LLM call would add latency to the request path for no security.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from valuemaxx.auth.keys import (
    KEY_PREFIX,
    fingerprint,
    hash_ingest_key,
    mint_ingest_key,
)
from valuemaxx.core.ids import TenantId

TENANT = TenantId(UUID("00000000-0000-4000-8000-000000000001"))
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


def test_minted_key_is_prefixed_and_long_enough_to_be_unguessable() -> None:
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    assert minted.key.startswith(KEY_PREFIX)
    # 32 url-safe characters carry ~190 bits. Anything materially shorter is a
    # key someone can eventually enumerate against a public endpoint.
    assert len(minted.key) - len(KEY_PREFIX) >= 32


def test_two_mints_never_collide() -> None:
    keys = {mint_ingest_key(tenant_id=TENANT, now=lambda: NOW).key for _ in range(200)}

    assert len(keys) == 200


def test_the_record_never_contains_the_key() -> None:
    """The whole point. A stored key is a key that leaks with the database."""
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    serialized = minted.record.model_dump_json()
    assert minted.key not in serialized
    secret = minted.key.removeprefix(KEY_PREFIX)
    assert secret not in serialized


def test_hash_matches_the_minted_record() -> None:
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    assert hash_ingest_key(minted.key) == minted.record.key_hash


def test_hashing_is_stable_and_differs_per_key() -> None:
    a = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)
    b = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    assert hash_ingest_key(a.key) == hash_ingest_key(a.key)
    assert hash_ingest_key(a.key) != hash_ingest_key(b.key)


def test_hash_is_hex_sha256() -> None:
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    assert len(minted.record.key_hash) == 64
    assert all(c in "0123456789abcdef" for c in minted.record.key_hash)


def test_fingerprint_identifies_a_key_without_revealing_it() -> None:
    """Shown in the console so someone can tell two keys apart when revoking one."""
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    fp = fingerprint(minted.key)
    assert fp.endswith(minted.key[-4:])
    assert len(fp) <= 12
    assert minted.key not in fp


def test_record_is_bound_to_its_tenant() -> None:
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    assert minted.record.tenant_id == TENANT
    assert minted.record.created_at == NOW
    assert minted.record.revoked_at is None


def test_a_key_with_the_wrong_prefix_does_not_hash_to_a_stored_key() -> None:
    """The prefix is part of the credential, not decoration."""
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)
    tampered = minted.key.removeprefix(KEY_PREFIX)

    assert hash_ingest_key(tampered) != minted.record.key_hash


@pytest.mark.parametrize("bad", ["", "   ", "vmx_", "not-a-key"])
def test_garbage_still_hashes_without_raising(bad: str) -> None:
    """Verification must not crash on hostile input — it just fails to match."""
    minted = mint_ingest_key(tenant_id=TENANT, now=lambda: NOW)

    assert hash_ingest_key(bad) != minted.record.key_hash
