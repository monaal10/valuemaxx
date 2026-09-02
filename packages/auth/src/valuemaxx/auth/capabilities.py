"""Ingest-key capabilities, projected onto every surface from here (§3.3, H5).

Issuing a key is deliberately a capability rather than a bespoke console route.
The console is a projection like the CLI and MCP; a key you can only mint from a
browser is a key that cannot be minted from a deploy script, and that is exactly
the workflow a customer automating onboarding needs.

The issued key crosses the wire once, in this response, and is never persisted.
Everything stored is in :class:`~valuemaxx.domain.ingest_key.IngestKeyRecord`, which
carries a hash and no secret material.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Final
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator
from valuemaxx.auth.keys import mint_ingest_key
from valuemaxx.auth.secrets import SecretBox, last_four
from valuemaxx.capabilities import CapabilitySpec, Mode, Surface, capability
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.provider_key import ProviderCredential

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from uuid import UUID

    from valuemaxx.domain.ingest_key import IngestKeyRecord

    NowFn = Callable[[], datetime]
    RecordWriter = Callable[[IngestKeyRecord], None]


class IssueIngestKeyInput(BaseModel):
    """Issue a key for the calling tenant.

    ``tenant_id`` is overridden by the API projection from the authenticated
    principal, so a caller cannot mint a key for someone else's account.
    """

    tenant_id: str
    label: str = Field(default="", max_length=64)
    """Optional human label, so a workspace with several keys can tell them apart."""


class IssueIngestKeyOutput(BaseModel):
    """The one and only time the key exists outside the caller's hands."""

    key: str
    """Shown once. We keep a hash, so this cannot be recovered — losing it means
    issuing a new one."""

    key_id: str
    fingerprint: str
    gateway_url: str


def build_issue_ingest_key(
    *,
    write: RecordWriter,
    now: NowFn,
    gateway_url: str,
) -> CapabilitySpec[IssueIngestKeyInput, IssueIngestKeyOutput]:
    """Build the ``issue_ingest_key`` capability over an injected record writer.

    The writer is injected rather than imported so this package does not reach
    into storage — the logic packages expose capabilities and must not know how
    anything is persisted (AGENTS.md §3.2).
    """

    def handler(request: IssueIngestKeyInput) -> IssueIngestKeyOutput:
        minted = mint_ingest_key(tenant_id=TenantId(_as_uuid(request.tenant_id)), now=now)
        write(minted.record)
        return IssueIngestKeyOutput(
            key=minted.key,
            key_id=minted.record.id,
            fingerprint=minted.record.fingerprint,
            gateway_url=gateway_url,
        )

    return capability(
        name="issue_ingest_key",
        input_model=IssueIngestKeyInput,
        output_model=IssueIngestKeyOutput,
        handler=handler,
        description=(
            "Issue an ingest key for the calling tenant. The key is returned once and "
            "never stored; only a hash is kept."
        ),
        # No NOTIFY surface: a digest that mails out a live credential would be a
        # credential in an inbox, and inboxes are not secret stores.
        surfaces=Surface.API | Surface.MCP | Surface.CLI,
        mode=Mode.REQUEST_RESPONSE,
    )


def _as_uuid(raw: str) -> UUID:
    from uuid import UUID as _UUID

    return _UUID(raw)


# ---- provider keys ------------------------------------------------------------------
#
# A customer's own LLM provider credentials. Held because a hosted product leaves no
# alternative — a customer cannot set an environment variable on our servers, so
# either we hold the key or the optimization loop cannot run a candidate model.
#
# One rule runs through all of this: the plaintext key crosses the wire exactly once,
# inbound, and never comes back out. Not in the save response, not in a listing, not
# in a log. A key that comes back out is a key in a browser history, a proxy log and
# eventually a screenshot in a support ticket.

SUPPORTED_PROVIDERS: Final = ("openai", "anthropic", "gemini", "deepseek", "openrouter")
"""The providers a stored key can be used with — the gateway's own route names.

Validated rather than free text because a typo would store a key nothing ever reads:
the user would see "saved" while their optimization silently never ran.
"""


class SaveProviderKeyInput(BaseModel):
    """Store one provider key for the calling tenant."""

    tenant_id: str
    provider: str
    key: str
    label: str = Field(default="", max_length=64)

    @field_validator("provider")
    @classmethod
    def _known_provider(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in SUPPORTED_PROVIDERS:
            msg = f"provider must be one of {', '.join(SUPPORTED_PROVIDERS)}"
            raise ValueError(msg)
        return normalized

    @field_validator("key")
    @classmethod
    def _key_is_present(cls, value: str) -> str:
        # Pasting from a provider console picks up a trailing newline surprisingly
        # often, and the provider then rejects it with a generic 401 that says
        # nothing about the whitespace.
        trimmed = value.strip()
        if not trimmed:
            msg = "key must not be blank"
            raise ValueError(msg)
        return trimmed


class SavedProviderKey(BaseModel):
    """What the caller learns after saving. Deliberately not much."""

    provider: str
    last_four: str
    label: str
    created_at: datetime


class ListProviderKeysInput(BaseModel):
    """List the calling tenant's provider keys."""

    tenant_id: str


class ProviderKeySummary(BaseModel):
    """One stored key, as the console sees it.

    No ciphertext. It is not usable on its own, but it is exactly the thing an
    attacker holding the master key would need, and there is no reason for it to
    leave the server.
    """

    provider: str
    last_four: str
    label: str
    created_at: datetime
    revoked_at: datetime | None
    is_active: bool


class ListProviderKeysOutput(BaseModel):
    """Every provider key the tenant has, revoked ones included."""

    keys: tuple[ProviderKeySummary, ...]


class RevokeProviderKeyInput(BaseModel):
    """Revoke the calling tenant's key for one provider."""

    tenant_id: str
    provider: str


class RevokedProviderKey(BaseModel):
    """Confirmation that a key is dead."""

    provider: str
    revoked_at: datetime


def build_save_provider_key(
    *,
    save: Callable[[ProviderCredential], None],
    box: SecretBox,
    now: NowFn,
) -> CapabilitySpec[SaveProviderKeyInput, SavedProviderKey]:
    """Build the ``save_provider_key`` capability over an injected writer."""

    def handler(request: SaveProviderKeyInput) -> SavedProviderKey:
        sealed = box.seal(request.key)
        moment = now()
        credential = ProviderCredential(
            tenant_id=TenantId(_as_uuid(request.tenant_id)),
            id=f"pk_{uuid4().hex}",
            provider=request.provider,
            ciphertext=sealed.ciphertext,
            nonce=sealed.nonce,
            last_four=last_four(request.key),
            label=request.label,
            created_at=moment,
        )
        save(credential)
        return SavedProviderKey(
            provider=credential.provider,
            last_four=credential.last_four,
            label=credential.label,
            created_at=moment,
        )

    return capability(
        name="save_provider_key",
        input_model=SaveProviderKeyInput,
        output_model=SavedProviderKey,
        handler=handler,
        description=(
            "Store an LLM provider key for the calling tenant. The key is encrypted at "
            "rest and never returned by any read."
        ),
        # No MCP surface. Listing and revoking are fine for an agent; pasting a live
        # credential through one is not — a prompt-injected agent that can save a
        # provider key can redirect a tenant's spend to a key an attacker controls.
        surfaces=Surface.API | Surface.CLI,
        mode=Mode.REQUEST_RESPONSE,
    )


def build_list_provider_keys(
    *,
    list_keys: Callable[[TenantId], Sequence[ProviderCredential]],
) -> CapabilitySpec[ListProviderKeysInput, ListProviderKeysOutput]:
    """Build the ``list_provider_keys`` capability over an injected reader."""

    def handler(request: ListProviderKeysInput) -> ListProviderKeysOutput:
        tenant = TenantId(_as_uuid(request.tenant_id))
        return ListProviderKeysOutput(
            keys=tuple(
                ProviderKeySummary(
                    provider=record.provider,
                    last_four=record.last_four,
                    label=record.label,
                    created_at=record.created_at,
                    revoked_at=record.revoked_at,
                    is_active=record.is_active,
                )
                for record in list_keys(tenant)
            )
        )

    return capability(
        name="list_provider_keys",
        input_model=ListProviderKeysInput,
        output_model=ListProviderKeysOutput,
        handler=handler,
        description=(
            "List the calling tenant's stored provider keys. Returns a last-four hint "
            "and never key material."
        ),
        surfaces=Surface.API | Surface.MCP | Surface.CLI,
        mode=Mode.REQUEST_RESPONSE,
    )


def build_revoke_provider_key(
    *,
    revoke: Callable[[TenantId, str, datetime], None],
    now: NowFn,
) -> CapabilitySpec[RevokeProviderKeyInput, RevokedProviderKey]:
    """Build the ``revoke_provider_key`` capability over an injected writer."""

    def handler(request: RevokeProviderKeyInput) -> RevokedProviderKey:
        moment = now()
        revoke(TenantId(_as_uuid(request.tenant_id)), request.provider, moment)
        return RevokedProviderKey(provider=request.provider, revoked_at=moment)

    return capability(
        name="revoke_provider_key",
        input_model=RevokeProviderKeyInput,
        output_model=RevokedProviderKey,
        handler=handler,
        description="Revoke the calling tenant's stored key for one provider.",
        surfaces=Surface.API | Surface.MCP | Surface.CLI,
        mode=Mode.REQUEST_RESPONSE,
    )


__all__ = [
    "SUPPORTED_PROVIDERS",
    "IssueIngestKeyInput",
    "IssueIngestKeyOutput",
    "ListProviderKeysInput",
    "ListProviderKeysOutput",
    "ProviderKeySummary",
    "RevokeProviderKeyInput",
    "RevokedProviderKey",
    "SaveProviderKeyInput",
    "SavedProviderKey",
    "build_issue_ingest_key",
    "build_list_provider_keys",
    "build_revoke_provider_key",
    "build_save_provider_key",
]
