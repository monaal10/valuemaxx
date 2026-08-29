"""Signature verification for the direct inbound path, per provider.

There is no single scheme. A shared HMAC-over-the-body function is right for a webhook
we specify ourselves, and wrong for every provider that signs something else: Stripe
signs `timestamp.payload` and carries a versioned, comma-delimited header, so verifying
it as a plain body HMAC rejects every genuine delivery while looking correct in review.

Every verifier here checks the RAW bytes before anything parses them, which is the
ordering invariant the rest of the outcome path depends on.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING, Protocol

from valuemaxx.core import AtmError

if TYPE_CHECKING:
    from collections.abc import Mapping

STRIPE_TOLERANCE_SECONDS = 300
"""Stripe's own recommended replay window. A delivery signed outside it is refused
even when the signature is valid, because a valid signature on an hours-old body is
what a replay looks like."""


class InboundVerificationError(AtmError):
    """The presented signature did not verify. The body must not be parsed."""


class InboundVerifier(Protocol):
    def __call__(
        self, *, secret: bytes, body: bytes, headers: Mapping[str, str], now: int
    ) -> None: ...


def _header(headers: Mapping[str, str], name: str) -> str:
    for key, value in headers.items():
        if key.lower() == name:
            return value
    raise InboundVerificationError(f"missing {name} header")


def _verify_stripe(*, secret: bytes, body: bytes, headers: Mapping[str, str], now: int) -> None:
    raw = _header(headers, "stripe-signature")
    parts = dict(piece.split("=", 1) for piece in raw.split(",") if "=" in piece)
    timestamp = parts.get("t", "")
    presented = parts.get("v1", "")
    if not timestamp.isdigit() or not presented:
        raise InboundVerificationError("malformed stripe-signature header")
    if abs(now - int(timestamp)) > STRIPE_TOLERANCE_SECONDS:
        raise InboundVerificationError("stripe signature is outside the replay tolerance")
    expected = hmac.new(secret, f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, presented):
        raise InboundVerificationError("stripe signature verification failed")


def _verify_body_hmac(*, secret: bytes, body: bytes, headers: Mapping[str, str], now: int) -> None:
    del now
    presented = _header(headers, "x-vmx-signature")
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, presented):
        raise InboundVerificationError("signature verification failed")


_VERIFIERS: dict[str, InboundVerifier] = {"stripe": _verify_stripe}


def verifier_for(provider: str) -> InboundVerifier:
    """Return the verifier for ``provider``.

    The default is a plain HMAC over the body, which is what a provider whose webhook
    body we specify ourselves (a Zapier step, a Zendesk trigger) can produce.
    """
    return _VERIFIERS.get(provider, _verify_body_hmac)


__all__ = [
    "STRIPE_TOLERANCE_SECONDS",
    "InboundVerificationError",
    "InboundVerifier",
    "verifier_for",
]
