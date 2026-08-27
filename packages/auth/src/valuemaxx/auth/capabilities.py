"""Ingest-key capabilities, projected onto every surface from here (§3.3, H5).

Issuing a key is deliberately a capability rather than a bespoke console route.
The console is a projection like the CLI and MCP; a key you can only mint from a
browser is a key that cannot be minted from a deploy script, and that is exactly
the workflow a customer automating onboarding needs.

The issued key crosses the wire once, in this response, and is never persisted.
Everything stored is in :class:`~valuemaxx.core.ingest_key.IngestKeyRecord`, which
carries a hash and no secret material.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field
from valuemaxx.auth.keys import mint_ingest_key
from valuemaxx.capabilities import CapabilitySpec, Mode, Surface, capability
from valuemaxx.core.ids import TenantId

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime
    from uuid import UUID

    from valuemaxx.core.ingest_key import IngestKeyRecord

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


__all__ = [
    "IssueIngestKeyInput",
    "IssueIngestKeyOutput",
    "build_issue_ingest_key",
]
