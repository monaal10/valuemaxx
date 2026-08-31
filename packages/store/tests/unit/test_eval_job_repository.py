"""Storing an eval binding and the jobs dispatched against it."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from valuemaxx.core.eval import (
    EvalBaseUrlEnv,
    EvalJobArm,
    EvalJobRecord,
    EvalJobStatus,
    EvalOutputFormat,
    EvalRepoBinding,
    EvalRunnerSpec,
)
from valuemaxx.core.ids import TenantId
from valuemaxx.store.repositories import PgEvalJobRepository, PgEvalRepoBindingRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_TENANT = TenantId(uuid4())
_OTHER = TenantId(uuid4())
_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)


def _binding() -> EvalRepoBinding:
    return EvalRepoBinding(
        tenant_id=_TENANT,
        call_site_id="cs_1",
        repository="acme/app",
        repository_id="12345",
        default_branch="main",
        spec=EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=1800,
        ),
        confirmed_at=_NOW,
    )


def _job(token: str = "tok_a", tenant: TenantId = _TENANT, job_id: str = "job_1") -> EvalJobRecord:
    return EvalJobRecord(
        tenant_id=tenant,
        job_id=job_id,
        experiment_id="exp_1",
        call_site_id="cs_1",
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        arms=(
            EvalJobArm(variant="incumbent", config_identity="a" * 64),
            EvalJobArm(variant="candidate", config_identity="b" * 64),
        ),
        status=EvalJobStatus.ISSUED,
        issued_at=_NOW,
        deadline=_NOW,
    )


@pytest.mark.asyncio
async def test_a_binding_round_trips_with_its_confirmed_command(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgEvalRepoBindingRepository(sessionmaker)
    await repo.upsert(_TENANT, _binding())
    loaded = await repo.get_for_call_site(_TENANT, "cs_1")
    assert loaded is not None
    assert loaded.spec.command == ("bun", "run", "eval")
    assert loaded.repository_id == "12345"


@pytest.mark.asyncio
async def test_a_binding_is_invisible_to_another_tenant(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgEvalRepoBindingRepository(sessionmaker)
    await repo.upsert(_TENANT, _binding())
    assert await repo.get_for_call_site(_OTHER, "cs_1") is None


@pytest.mark.asyncio
async def test_a_presented_token_resolves_to_its_job_across_tenants(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """How a run arriving from a customer's CI discovers which tenant it belongs to."""
    repo = PgEvalJobRepository(sessionmaker)
    await repo.insert(_TENANT, _job())
    found = await repo.resolve_by_token_hash(hashlib.sha256(b"tok_a").hexdigest())
    assert found is not None
    assert found.tenant_id == _TENANT
    assert {arm.variant for arm in found.arms} == {"incumbent", "candidate"}


@pytest.mark.asyncio
async def test_an_unknown_token_resolves_to_nobody(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgEvalJobRepository(sessionmaker)
    await repo.insert(_TENANT, _job())
    assert await repo.resolve_by_token_hash("f" * 64) is None


@pytest.mark.asyncio
async def test_a_job_is_reported_exactly_once(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """A second result would silently overwrite the first comparison."""
    repo = PgEvalJobRepository(sessionmaker)
    await repo.insert(_TENANT, _job())
    await repo.mark_reported(_TENANT, "job_1")
    assert (await repo.get(_TENANT, "job_1")).status is EvalJobStatus.REPORTED  # type: ignore[union-attr]

    # The guard is in the WHERE clause, so a second close is a no-op, not a re-open.
    await repo.mark_reported(_TENANT, "job_1")
    assert (await repo.get(_TENANT, "job_1")).status is EvalJobStatus.REPORTED  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_one_tenant_cannot_close_anothers_job(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    repo = PgEvalJobRepository(sessionmaker)
    await repo.insert(_TENANT, _job())
    await repo.mark_reported(_OTHER, "job_1")
    assert (await repo.get(_TENANT, "job_1")).status is EvalJobStatus.ISSUED  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_a_repository_id_resolves_to_its_binding_across_tenants(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """How a run from a customer's CI discovers its tenant: it only has an OIDC token."""
    repo = PgEvalRepoBindingRepository(sessionmaker)
    await repo.upsert(_TENANT, _binding())
    found = await repo.resolve_by_repository_id("12345")
    assert found is not None
    assert found.tenant_id == _TENANT
    assert await repo.resolve_by_repository_id("99999") is None


@pytest.mark.asyncio
async def test_only_an_open_job_is_returned_for_an_experiment(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """A reported job must not be handed out again; its comparison is already made."""
    repo = PgEvalJobRepository(sessionmaker)
    await repo.insert(_TENANT, _job())
    assert (await repo.get_for_experiment(_TENANT, "exp_1")) is not None
    await repo.mark_reported(_TENANT, "job_1")
    assert (await repo.get_for_experiment(_TENANT, "exp_1")) is None


@pytest.mark.asyncio
async def test_an_installation_resolves_to_the_tenant_that_linked_it(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """How an inbound GitHub webhook acquires a tenant: it arrives with none."""
    from valuemaxx.core.eval import GithubInstalledRepo
    from valuemaxx.store.repositories import PgGithubInstallRepository

    repo = PgGithubInstallRepository(sessionmaker)
    await repo.upsert(
        _TENANT,
        GithubInstalledRepo(
            tenant_id=_TENANT,
            repository="acme/app",
            repository_id="12345",
            installation_id="77",
            installed_at=_NOW,
        ),
    )
    assert await repo.resolve_tenant("77") == _TENANT
    # An installation nobody linked resolves to nobody, and is dropped with a reason.
    assert await repo.resolve_tenant("99") is None


@pytest.mark.asyncio
async def test_a_repository_name_lookup_stays_tenant_scoped(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    """A name is not a credential; a global lookup would leak another tenant's repos."""
    from valuemaxx.core.eval import GithubInstalledRepo
    from valuemaxx.store.repositories import PgGithubInstallRepository

    repo = PgGithubInstallRepository(sessionmaker)
    await repo.upsert(
        _TENANT,
        GithubInstalledRepo(
            tenant_id=_TENANT,
            repository="acme/app",
            repository_id="12345",
            installation_id="77",
            installed_at=_NOW,
        ),
    )
    assert await repo.get_by_name(_TENANT, "acme/app") is not None
    assert await repo.get_by_name(_OTHER, "acme/app") is None
