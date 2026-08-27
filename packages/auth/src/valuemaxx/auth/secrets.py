"""Sealing a customer's provider key so it can be stored without being readable.

This is a deliberate change of stance from the rest of the codebase, and it is worth
naming rather than slipping in. Everywhere else valuemaxx refuses to hold provider
credentials — ``resolve_provider_key`` reads an environment variable, and its comment
says "never stored". That was right for a self-hosted tool, where the operator and
the key's owner are the same person.

They are not the same person in a hosted product. A customer cannot set an
environment variable on our servers, so either we hold their key or the optimization
loop cannot run a candidate model at all — and running candidate models is the
product. So we hold it, encrypted, under these rules:

* **AES-256-GCM**, which authenticates as well as encrypts: edited ciphertext is
  refused rather than decrypted into some other key we would then send to a provider.
* **A fresh nonce per seal.** Two tenants storing the same key must not produce
  identical rows, which would tell anyone with database access that they match.
* **The master key never touches the database.** It lives in the environment
  (``VALUEMAXX_SECRETS_KEY``), so a database dump alone decrypts nothing.
* **Plaintext leaves this module only to be sent to the provider.** No read API
  returns it; the console gets a last-four.
"""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_KEY_BYTES = 32
"""AES-256. Not configurable: a shorter key here would be a silent downgrade."""

_NONCE_BYTES = 12
"""The size AES-GCM is specified for. Random per seal — at 96 bits the chance of a
collision across any realistic number of keys is far below the chance of the
database being compromised by other means."""


@dataclass(frozen=True, slots=True)
class SealedSecret:
    """An encrypted secret, as stored. Contains no usable key material."""

    ciphertext: str
    """Base64 of the AES-GCM output, tag included."""

    nonce: str
    """Base64 of the per-seal nonce. Not secret — it must not repeat, that is all."""


class SecretBox:
    """Seals and opens secrets under one master key."""

    def __init__(self, master_key: str) -> None:
        """Build a box from a base64url-encoded 32-byte master key.

        Raises:
            ValueError: the key is not 32 bytes once decoded. Refusing here means a
                mis-set key is an obvious failure at boot, rather than a stream of
                authentication errors at the provider that look like the customer
                typed their own key wrong.
        """
        try:
            raw = base64.urlsafe_b64decode(_pad(master_key))
        except (ValueError, TypeError) as exc:
            msg = "VALUEMAXX_SECRETS_KEY must be base64url of 32 bytes"
            raise ValueError(msg) from exc
        if len(raw) != _KEY_BYTES:
            msg = f"VALUEMAXX_SECRETS_KEY must decode to 32 bytes, got {len(raw)}"
            raise ValueError(msg)
        self._cipher = AESGCM(raw)

    def seal(self, plaintext: str) -> SealedSecret:
        """Encrypt one secret under a fresh nonce."""
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = self._cipher.encrypt(nonce, plaintext.encode("utf-8"), None)
        return SealedSecret(
            ciphertext=base64.urlsafe_b64encode(ciphertext).decode("ascii"),
            nonce=base64.urlsafe_b64encode(nonce).decode("ascii"),
        )

    def open_parts(self, ciphertext: str, nonce: str) -> str:
        """Open a secret from its stored columns, without rebuilding the dataclass."""
        return self.open(SealedSecret(ciphertext=ciphertext, nonce=nonce))

    def open(self, sealed: SealedSecret) -> str:
        """Decrypt one secret.

        Raises:
            ValueError: the ciphertext was tampered with, or the master key is
                wrong. Both are the same failure from here and both must be loud.
        """
        try:
            raw = self._cipher.decrypt(
                base64.urlsafe_b64decode(_pad(sealed.nonce)),
                base64.urlsafe_b64decode(_pad(sealed.ciphertext)),
                None,
            )
        except (InvalidTag, ValueError, TypeError) as exc:
            # Deliberately one message for both causes: distinguishing "wrong key"
            # from "tampered" tells an attacker which of the two they achieved.
            msg = "secret could not be decrypted (wrong master key, or altered ciphertext)"
            raise ValueError(msg) from exc
        return raw.decode("utf-8")


def generate_master_key() -> str:
    """A fresh base64url master key, for `VALUEMAXX_SECRETS_KEY`."""
    return base64.urlsafe_b64encode(os.urandom(_KEY_BYTES)).decode("ascii")


def last_four(secret: str) -> str:
    """The last four characters, so a user can tell two of their keys apart.

    A key short enough that its last four would be most of it is masked entirely —
    the point is to identify a key, never to reconstruct one.
    """
    return secret[-4:] if len(secret) > 8 else "****"


def _pad(value: str) -> bytes:
    """Base64 without padding is common in env vars; restore it before decoding."""
    raw = value.encode("ascii")
    return raw + b"=" * (-len(raw) % 4)


__all__ = ["SealedSecret", "SecretBox", "generate_master_key", "last_four"]
