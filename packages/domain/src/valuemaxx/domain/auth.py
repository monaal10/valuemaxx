"""The authenticated principal — who is calling, and which tenant they act for.

Every request that reaches a capability carries a :class:`Principal`. It is the only
thing that may set ``tenant_id``: the API projection overrides whatever the body
claimed with the tenant on the principal, so a caller can never act outside its own
account (§3.2, and the note atop ``valuemaxx.api.projection``).

Two kinds exist and they are deliberately not interchangeable:

* ``session`` — a human in the console, holding a browser session issued by the
  identity provider. Carries an email and an expiry.
* ``ingest_key`` — the gateway or an SDK, holding a ``vmx_`` key. Not a person: no
  inbox, and no expiry of its own (a key is revoked, not expired).

The distinction matters because some operations are only ever a human's to perform.
Authorizing a production deployment is the obvious one: an ingest key must never be
able to change what a customer's traffic runs against.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field
from valuemaxx.core.base import TenantScopedModel


class PrincipalKind(StrEnum):
    """How the caller authenticated. A closed vocabulary of exactly two."""

    SESSION = "session"
    INGEST_KEY = "ingest_key"


class Principal(TenantScopedModel):
    """One authenticated caller, structurally bound to one tenant.

    Inherits ``tenant_id`` (required, non-nullable) and the naive-datetime rejection
    from :class:`~valuemaxx.core.base.TenantScopedModel`, so a principal without a
    tenant — or with an ambiguous expiry — cannot be constructed at all.
    """

    subject: str = Field(min_length=1)
    """The identity provider's stable id for this caller. Never an email: people
    change addresses, and a rebound address must not silently become a new user."""

    kind: PrincipalKind

    email: str | None = None
    """Present on a session principal, absent on an ingest key."""

    display_name: str | None = None

    expires_at: datetime | None = None
    """When the session stops being valid. ``None`` for an ingest key, which is
    revoked rather than expired."""


__all__ = ["Principal", "PrincipalKind"]
