"""Sealing a customer's provider key so it can be stored without being readable.

This is a change of stance and worth naming. Everywhere else the codebase refuses
to hold provider credentials: `resolve_provider_key` reads an environment variable
and the comment on it says "never stored". That was correct for a self-hosted tool,
where the operator and the key's owner are the same person.

They are not the same person in a hosted product. A customer cannot set an
environment variable on our servers, so either we hold their key or the optimization
loop cannot run the candidate model at all — which is the entire product. So we hold
it, encrypted, and the rules that follow from that are what these tests pin:

* it is encrypted at rest with an authenticated cipher, so tampering is detected
  rather than decrypting into something else;
* the same key sealed twice produces different ciphertext, so equal ciphertexts
  never reveal that two tenants use the same key;
* a wrong master key fails loudly instead of returning rubbish;
* what we keep alongside it is a last-four, which is not enough to use.
"""

from __future__ import annotations

import pytest
from valuemaxx.auth.secrets import SealedSecret, SecretBox, generate_master_key, last_four

_MASTER = generate_master_key()


def test_a_sealed_secret_round_trips() -> None:
    box = SecretBox(_MASTER)
    sealed = box.seal("sk-ant-api03-REALKEY")

    assert box.open(sealed) == "sk-ant-api03-REALKEY"


def test_the_plaintext_never_appears_in_the_sealed_form() -> None:
    box = SecretBox(_MASTER)
    sealed = box.seal("sk-ant-api03-REALKEY")

    assert "REALKEY" not in sealed.ciphertext
    assert "REALKEY" not in sealed.nonce


def test_sealing_the_same_key_twice_gives_different_ciphertext() -> None:
    """A fresh nonce every time. Without it, two tenants storing the same key would
    have identical rows — which tells anyone with database access that they do."""
    box = SecretBox(_MASTER)

    assert box.seal("sk-same").ciphertext != box.seal("sk-same").ciphertext


def test_a_tampered_ciphertext_is_refused_rather_than_decrypted() -> None:
    """AES-GCM authenticates. A cipher without that would happily decrypt edited
    ciphertext into a different key, and we would send someone else's request with
    it."""
    box = SecretBox(_MASTER)
    sealed = box.seal("sk-ant-api03-REALKEY")
    tampered = SealedSecret(
        ciphertext=("A" if sealed.ciphertext[0] != "A" else "B") + sealed.ciphertext[1:],
        nonce=sealed.nonce,
    )

    with pytest.raises(ValueError, match="could not be decrypted"):
        box.open(tampered)


def test_the_wrong_master_key_fails_loudly() -> None:
    """A rotated or mis-set master key must be an obvious error at the first read,
    not a stream of authentication failures at the provider that look like the
    customer typed their key wrong."""
    sealed = SecretBox(_MASTER).seal("sk-ant-api03-REALKEY")

    with pytest.raises(ValueError, match="could not be decrypted"):
        SecretBox(generate_master_key()).open(sealed)


def test_a_master_key_of_the_wrong_size_is_refused_at_construction() -> None:
    """Refuse at boot, not at the first customer request."""
    with pytest.raises(ValueError, match="32 bytes"):
        SecretBox("too-short")


def test_last_four_is_a_hint_and_not_a_credential() -> None:
    assert last_four("sk-ant-api03-abcd1234") == "1234"


def test_last_four_of_a_short_string_reveals_nothing() -> None:
    """A key short enough that its last four are most of it should not be echoed."""
    assert last_four("abc") == "****"
