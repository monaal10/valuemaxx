"""The authenticated principal — who is calling, and which tenant they act for.

A principal is how a request earns its ``tenant_id``. Two kinds exist and they are
NOT interchangeable: a browser session (a human in the console) and an ingest key
(the gateway and the SDKs). Both resolve to exactly one tenant, and neither may be
constructed without one — the same structural isolation ``TenantScopedModel``
gives every event (§3.2).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.auth import Principal, PrincipalKind

TENANT = TenantId(UUID("00000000-0000-4000-8000-000000000001"))
EXPIRES = datetime(2026, 9, 1, tzinfo=UTC)


def test_session_principal_carries_its_tenant_and_subject() -> None:
    principal = Principal(
        tenant_id=TENANT,
        subject="usr_abc123",
        kind=PrincipalKind.SESSION,
        email="engineer@acme.dev",
        expires_at=EXPIRES,
    )

    assert principal.tenant_id == TENANT
    assert principal.subject == "usr_abc123"
    assert principal.kind is PrincipalKind.SESSION


def test_ingest_key_principal_needs_no_email() -> None:
    """The gateway is not a person. An ingest principal has a subject, not an inbox."""
    principal = Principal(
        tenant_id=TENANT,
        subject="key_7f2a",
        kind=PrincipalKind.INGEST_KEY,
    )

    assert principal.email is None
    assert principal.expires_at is None


def test_principal_cannot_be_constructed_without_a_tenant() -> None:
    with pytest.raises(ValidationError):
        Principal.model_validate({"subject": "usr_abc123", "kind": PrincipalKind.SESSION})


def test_principal_rejects_a_naive_expiry() -> None:
    """Time is tz-aware or it is not time. A naive expiry is an ambiguous expiry."""
    with pytest.raises(ValidationError):
        Principal(
            tenant_id=TENANT,
            subject="usr_abc123",
            kind=PrincipalKind.SESSION,
            expires_at=datetime(2026, 9, 1),
        )


def test_principal_rejects_an_empty_subject() -> None:
    with pytest.raises(ValidationError):
        Principal(tenant_id=TENANT, subject="", kind=PrincipalKind.SESSION)


def test_principal_is_frozen() -> None:
    principal = Principal(tenant_id=TENANT, subject="usr_abc123", kind=PrincipalKind.INGEST_KEY)
    with pytest.raises(ValidationError):
        principal.subject = "usr_someone_else"


def test_principal_forbids_unknown_fields() -> None:
    """A stray field is a typo or an attack. Neither should validate.

    Built through ``model_validate`` rather than the constructor: the extra field
    is the point of the test, and a type checker would reject it at the call site
    before pydantic ever got to refuse it at runtime.
    """
    with pytest.raises(ValidationError):
        Principal.model_validate(
            {
                "tenant_id": TENANT,
                "subject": "usr_abc123",
                "kind": PrincipalKind.SESSION,
                "is_admin": True,
            }
        )


def test_principal_kind_is_a_closed_vocabulary() -> None:
    assert {member.value for member in PrincipalKind} == {"session", "ingest_key"}
