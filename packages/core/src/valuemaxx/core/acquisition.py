"""Bounded self-reported campaign provenance; never proof of company acquisition."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator
from pydantic_core import PydanticCustomError
from valuemaxx.core.base import StrictModel, TenantScopedModel
from valuemaxx.core.ids import TenantId

AcquisitionSource = Literal[
    "x", "linkedin", "hn", "producthunt", "seo", "direct", "referral", "unknown"
]
CampaignId = Annotated[str, Field(max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]


class AcquisitionContext(StrictModel):
    """Bounded campaign labels shared by input and persisted receipt."""

    source: AcquisitionSource
    campaign: CampaignId | None = None


class RecordAcquisitionInput(TenantScopedModel, AcquisitionContext):
    """Expected organization is a consistency check, never tenant authority."""

    expected_organization_id: TenantId

    @model_validator(mode="after")
    def same_authenticated_organization(self) -> Self:
        """Reject a cross-tab organization switch before persisting attribution."""
        if self.expected_organization_id != self.tenant_id:
            raise PydanticCustomError(
                "organization_changed", "active organization changed; receipt not recorded"
            )
        return self


class AcquisitionRecord(TenantScopedModel, AcquisitionContext):
    """First receipt for a tenant, timestamped by the server and immutable."""

    received_at: datetime


class RecordAcquisitionOutput(StrictModel):
    """A successful receipt is not evidence of a new company or causal credit."""

    recorded: bool
