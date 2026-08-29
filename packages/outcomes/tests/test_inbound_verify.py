"""Per-provider signature verification on the direct inbound path.

One shared HMAC function was not enough: Stripe signs `timestamp.payload` with a
versioned header, so verifying it as a plain body HMAC rejects every real delivery.
"""

from __future__ import annotations

import hashlib
import hmac

import pytest
from valuemaxx.outcomes.inbound_verify import (
    InboundVerificationError,
    verifier_for,
)

BODY = b'{"type":"invoice.paid","data":{"object":{"id":"in_1"}}}'
SECRET = b"whsec_test"


def _stripe_header(timestamp: int, body: bytes = BODY, secret: bytes = SECRET) -> str:
    signed = f"{timestamp}.".encode() + body
    mac = hmac.new(secret, signed, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={mac}"


def test_stripe_accepts_a_signature_over_timestamp_and_body() -> None:
    verify = verifier_for("stripe")
    verify(
        secret=SECRET,
        body=BODY,
        headers={"stripe-signature": _stripe_header(1000)},
        now=1000,
    )


def test_stripe_rejects_a_plain_body_hmac() -> None:
    """The exact bug a single shared verifier would have shipped."""
    plain = hmac.new(SECRET, BODY, hashlib.sha256).hexdigest()
    verify = verifier_for("stripe")
    with pytest.raises(InboundVerificationError):
        verify(
            secret=SECRET,
            body=BODY,
            headers={"stripe-signature": f"t=1000,v1={plain}"},
            now=1000,
        )


def test_stripe_rejects_a_replayed_delivery_outside_the_tolerance() -> None:
    verify = verifier_for("stripe")
    with pytest.raises(InboundVerificationError):
        verify(
            secret=SECRET,
            body=BODY,
            headers={"stripe-signature": _stripe_header(1000)},
            now=1000 + 60 * 60,
        )


def test_stripe_rejects_a_body_changed_after_signing() -> None:
    verify = verifier_for("stripe")
    with pytest.raises(InboundVerificationError):
        verify(
            secret=SECRET,
            body=BODY + b" ",
            headers={"stripe-signature": _stripe_header(1000)},
            now=1000,
        )


def test_the_default_verifier_is_a_plain_body_hmac() -> None:
    mac = hmac.new(SECRET, BODY, hashlib.sha256).hexdigest()
    verify = verifier_for("zendesk")
    verify(secret=SECRET, body=BODY, headers={"x-vmx-signature": mac}, now=1000)


def test_a_missing_signature_header_is_rejected_not_skipped() -> None:
    verify = verifier_for("zendesk")
    with pytest.raises(InboundVerificationError):
        verify(secret=SECRET, body=BODY, headers={}, now=1000)
