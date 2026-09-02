"""Binding may not run on a body nobody verified.

`receive_webhook` used to guarantee this by construction: one function, doing verify
then parse then bind, in that order. Splitting it so Path B can reuse the binding half
with a DIFFERENT verifier trades that structural guarantee for a convention, unless
something else carries it.

`VerifiedBody` is what carries it. `bind_and_emit` takes one, and only a verifier
returns one, so "bind without verifying" stops being a discipline and becomes a thing
you cannot express.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from valuemaxx.core import SignalClass, TenantId
from valuemaxx.core.wire import RunIdInjectionSpec
from valuemaxx.outcomes.instrument.emitter import OutcomeEmitter
from valuemaxx.outcomes.repository import InMemoryOutcomeEventRepository
from valuemaxx.outcomes.schema import MatchSpec, OutcomeRule
from valuemaxx.outcomes.signal import SystemSignalClassMapper
from valuemaxx.outcomes.webhook import (
    VerifiedBody,
    WebhookRequest,
    WebhookSecurity,
    WebhookSignatureError,
    bind_and_emit,
    verified_by,
    verify_webhook,
)

TENANT = TenantId(uuid4())
AT = datetime(2026, 8, 29, tzinfo=UTC)


def test_a_verified_body_cannot_be_built_without_going_through_a_verifier() -> None:
    """The whole point: forging one must be impossible to do by accident."""
    with pytest.raises(TypeError):
        VerifiedBody(source="stripe", body=b"{}")  # type: ignore[call-arg]


def test_verifying_returns_a_body_that_binding_will_accept() -> None:
    import hashlib
    import hmac

    body = b'{"type":"invoice.paid"}'
    secret = "shh"
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    verified = verify_webhook(
        WebhookRequest(source="stripe", body=body, signature=signature, ingest_key="k"),
        WebhookSecurity(signing_secret=secret, ingest_key="k"),
    )
    assert isinstance(verified, VerifiedBody)
    assert verified.body == body
    assert verified.source == "stripe"


def test_a_bad_signature_yields_no_verified_body_at_all() -> None:
    """Not a flag on the result — there is no result to carry a flag."""
    with pytest.raises(WebhookSignatureError):
        verify_webhook(
            WebhookRequest(source="stripe", body=b"{}", signature="wrong", ingest_key="k"),
            WebhookSecurity(signing_secret="shh", ingest_key="k"),
        )


def test_a_wrong_ingest_key_is_rejected_even_when_the_signature_is_right() -> None:
    import hashlib
    import hmac

    body = b"{}"
    signature = hmac.new(b"shh", body, hashlib.sha256).hexdigest()
    with pytest.raises(WebhookSignatureError):
        verify_webhook(
            WebhookRequest(source="stripe", body=body, signature=signature, ingest_key="wrong"),
            WebhookSecurity(signing_secret="shh", ingest_key="k"),
        )


def test_bind_and_emit_binds_a_body_a_different_verifier_vouched_for() -> None:
    """The point of the split: Path B verifies with Stripe's scheme, then binds here.

    Asserted through to the emitted outcome, not just to a VerifiedBody, because the
    reason for splitting was to reuse the BINDING half — a test that stopped at the
    token would pass with the binder unreachable.
    """
    repo = InMemoryOutcomeEventRepository()
    body = json.dumps(
        {
            "type": "payment_intent.succeeded",
            "data": {
                "object": {"amount": 1000, "customer": "cus_42", "metadata": {"run_id": "r-9"}}
            },
        }
    ).encode()

    result = bind_and_emit(
        verified_by("stripe", body),
        rule=_rule(),
        emitter=OutcomeEmitter(
            repository=repo,
            mapper=SystemSignalClassMapper(),
            clock=_FixedClock(),
            uuid_gen=_SeqUuid(),
        ),
        tenant_id=TENANT,
    )

    assert result.verified is True
    assert result.run_id == "r-9"
    assert result.extracted_via == "echo"
    assert len(repo.all_for_tenant(TENANT)) == 1


class _FixedClock:
    def now(self) -> datetime:
        return AT


class _SeqUuid:
    def __init__(self) -> None:
        self._n = 0

    def new(self) -> str:
        self._n += 1
        return f"o-{self._n}"


def _rule() -> OutcomeRule:
    return OutcomeRule(
        name="payment_succeeded",
        match=MatchSpec(webhook="stripe", event="payment_intent.succeeded"),
        value="data.object.amount",
        bind={"customer_id": "data.object.customer"},
        signal=SignalClass.OUTCOME_CONFIRMED.value,
        run_id_injection=RunIdInjectionSpec(
            sdk_call="stripe.PaymentIntent.create",
            inject_into="metadata.run_id",
            webhook_event="payment_intent.succeeded",
            extract_from="data.object.metadata.run_id",
        ),
    )
