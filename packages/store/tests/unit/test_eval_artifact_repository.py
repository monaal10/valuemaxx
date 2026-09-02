"""Storing the loaded, pinned suite a call site's evals run from."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalArtifact,
    EvalBaseUrlEnv,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
)
from valuemaxx.store.repositories import PgEvalArtifactRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_TENANT = TenantId(uuid4())
_OTHER = TenantId(uuid4())
_NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)


def _artifact(
    call_site: str = "cs_1",
    tenant: TenantId = _TENANT,
    checkpoint: str = "v3",
    egress: EvalEgressTier = EvalEgressTier.GATEWAY_ONLY,
    hosts: tuple[str, ...] = (),
) -> EvalArtifact:
    return EvalArtifact(
        tenant_id=tenant,
        call_site_id=call_site,
        sprite="vmx-abc123",
        checkpoint=checkpoint,
        egress=egress,
        allowed_hosts=hosts,
        spec=EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=900,
        ),
        built_at=_NOW,
    )


@pytest.mark.asyncio
async def test_an_artifact_round_trips_with_its_pinned_checkpoint(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgEvalArtifactRepository(sessionmaker)
    await repo.upsert(_TENANT, _artifact())
    loaded = await repo.get_for_call_site(_TENANT, "cs_1")
    assert loaded is not None
    assert (loaded.sprite, loaded.checkpoint) == ("vmx-abc123", "v3")
    assert loaded.spec.command == ("bun", "run", "eval")
    assert loaded.built_at == _NOW


@pytest.mark.asyncio
async def test_declared_hosts_survive_the_round_trip(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """What a run was permitted to reach is a fact about that run. Re-deriving it from
    the tier later would quietly rewrite what was granted."""
    repo = PgEvalArtifactRepository(sessionmaker)
    await repo.upsert(
        _TENANT,
        _artifact(egress=EvalEgressTier.DECLARED_HOSTS, hosts=("api.acme.com", "cdn.acme.com")),
    )
    loaded = await repo.get_for_call_site(_TENANT, "cs_1")
    assert loaded is not None
    assert loaded.egress is EvalEgressTier.DECLARED_HOSTS
    assert loaded.allowed_hosts == ("api.acme.com", "cdn.acme.com")


@pytest.mark.asyncio
async def test_a_second_upload_replaces_rather_than_appends(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """A superseded checkpoint names a filesystem we will never restore again. Keeping
    it would make "which suite runs here" a question with two answers."""
    repo = PgEvalArtifactRepository(sessionmaker)
    await repo.upsert(_TENANT, _artifact(checkpoint="v3"))
    await repo.upsert(_TENANT, _artifact(checkpoint="v9"))

    loaded = await repo.get_for_call_site(_TENANT, "cs_1")
    assert loaded is not None
    assert loaded.checkpoint == "v9"
    assert len(await repo.list_for_tenant(_TENANT)) == 1


@pytest.mark.asyncio
async def test_an_artifact_is_invisible_to_another_tenant(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """One tenant's sandbox must never be reachable through another's call site id."""
    repo = PgEvalArtifactRepository(sessionmaker)
    await repo.upsert(_TENANT, _artifact())
    assert await repo.get_for_call_site(_OTHER, "cs_1") is None
    assert await repo.list_for_tenant(_OTHER) == []


@pytest.mark.asyncio
async def test_two_tenants_may_hold_the_same_call_site_id(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """Call site ids are the customer's own; two customers naming one `cs_1` must not
    collide, and neither may clobber the other."""
    repo = PgEvalArtifactRepository(sessionmaker)
    await repo.upsert(_TENANT, _artifact(checkpoint="v3"))
    await repo.upsert(_OTHER, _artifact(tenant=_OTHER, checkpoint="v7"))

    mine = await repo.get_for_call_site(_TENANT, "cs_1")
    theirs = await repo.get_for_call_site(_OTHER, "cs_1")
    assert mine is not None
    assert theirs is not None
    assert (mine.checkpoint, theirs.checkpoint) == ("v3", "v7")


@pytest.mark.asyncio
async def test_listing_a_tenant_returns_every_call_site_with_a_suite(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """The control loop's entry point: which call sites have an eval substrate at all."""
    repo = PgEvalArtifactRepository(sessionmaker)
    await repo.upsert(_TENANT, _artifact(call_site="cs_b"))
    await repo.upsert(_TENANT, _artifact(call_site="cs_a"))

    assert [a.call_site_id for a in await repo.list_for_tenant(_TENANT)] == ["cs_a", "cs_b"]


@pytest.mark.asyncio
async def test_a_call_site_with_no_upload_reads_as_none(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """Absent, not empty. "No suite was uploaded" and "the suite found nothing" are
    different facts, and only one of them means the eval gate cannot run."""
    repo = PgEvalArtifactRepository(sessionmaker)
    assert await repo.get_for_call_site(_TENANT, "never_uploaded") is None
