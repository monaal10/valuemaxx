"""Eval repo bindings and dispatched jobs — what a customer's CI fetches to run.

Fulfils :class:`~valuemaxx.core.eval.EvalRepoBindingRepository` and
:class:`~valuemaxx.core.eval.EvalJobRepository` as virtual subclasses.

:meth:`PgEvalJobRepository.resolve_by_token_hash` is the one method here that is NOT
tenant-scoped, and deliberately so: it is how a job arriving from a customer's CI
discovers which tenant it belongs to, so there is nothing to scope by yet. The safety
comes from the hash being of our own randomness and from the globally-unique constraint
on the column — a hash resolves to one job or to nobody. Every other method is scoped,
so one tenant cannot read or close another's job by guessing an id.

No job token is stored. The token is what authorizes the gateway to serve a candidate
configuration, so only its SHA-256 lives here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select, update
from valuemaxx.core.eval.customer_eval import EvalJobRecord, EvalJobStatus, EvalRepoBinding
from valuemaxx.core.eval.repositories import EvalJobRepository, EvalRepoBindingRepository
from valuemaxx.store.mappers import as_utc
from valuemaxx.store.repositories._base import BaseRepository, as_row, upsert_stmt
from valuemaxx.store.tables import eval_job as job_table
from valuemaxx.store.tables import eval_repo_binding as binding_table
from valuemaxx.store.tenant_guard import require_tenant

if TYPE_CHECKING:
    from valuemaxx.core.ids import TenantId


def _load_binding(raw: object) -> EvalRepoBinding:
    row = as_row(raw)  # type: ignore[arg-type]
    # strict=False: the spec rides as JSON, and core models are strict on direct
    # construction but accept the serialized form through validation. SQLite's DBAPI
    # hands back naive datetimes where Postgres keeps the zone; core forbids naive ones.
    return EvalRepoBinding.model_validate(
        {**row, "confirmed_at": as_utc(row["confirmed_at"])}, strict=False
    )


def _load_job(raw: object) -> EvalJobRecord:
    row = as_row(raw)  # type: ignore[arg-type]
    return EvalJobRecord.model_validate(
        {
            **row,
            "issued_at": as_utc(row["issued_at"]),
            "deadline": as_utc(row["deadline"]),
        },
        strict=False,
    )


class PgEvalRepoBindingRepository(BaseRepository):
    """Async persistence for the repo and command a call site's evals run from."""

    async def upsert(self, tenant_id: TenantId, binding: EvalRepoBinding) -> None:
        """Insert or replace the binding for one call site."""
        values: dict[str, object] = {
            "call_site_id": binding.call_site_id,
            "tenant_id": tenant_id,
            "repository": binding.repository,
            "repository_id": binding.repository_id,
            "default_branch": binding.default_branch,
            "spec": binding.spec.model_dump(mode="json"),
            "confirmed_at": binding.confirmed_at,
        }
        async with self._sessions.begin() as session:
            await session.execute(
                upsert_stmt(session, binding_table, values, ["tenant_id", "call_site_id"])
            )

    async def get_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> EvalRepoBinding | None:
        """Fetch the binding for one call site, or None when evals were never wired."""
        stmt = require_tenant(select(binding_table), tenant_id, binding_table).where(
            binding_table.c.call_site_id == call_site_id
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().one_or_none()
        return None if row is None else _load_binding(row)

    async def resolve_by_repository_id(self, repository_id: str) -> EvalRepoBinding | None:
        """Resolve a GitHub repository id to its binding, across tenants.

        DELIBERATELY NOT tenant-scoped: this is the lookup that establishes the tenant
        for a run arriving from a customer's CI, so there is nothing to scope by yet.
        The repository id comes from a SIGNATURE-VERIFIED OIDC token, not from anything
        the caller wrote.
        """
        stmt = select(binding_table).where(binding_table.c.repository_id == repository_id)
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().first()
        return None if row is None else _load_binding(row)


class PgEvalJobRepository(BaseRepository):
    """Async persistence for dispatched eval jobs."""

    async def insert(self, tenant_id: TenantId, job: EvalJobRecord) -> None:
        """Record a newly dispatched job. Re-recording the same one is a no-op."""
        values: dict[str, object] = {
            "job_id": job.job_id,
            "tenant_id": tenant_id,
            "experiment_id": job.experiment_id,
            "call_site_id": job.call_site_id,
            "token_hash": job.token_hash,
            "arms": [arm.model_dump(mode="json") for arm in job.arms],
            "status": job.status.value,
            "issued_at": job.issued_at,
            "deadline": job.deadline,
        }
        async with self._sessions.begin() as session:
            await session.execute(upsert_stmt(session, job_table, values, ["tenant_id", "job_id"]))

    async def resolve_by_token_hash(self, token_hash: str) -> EvalJobRecord | None:
        """Resolve a presented token's hash to its job, across tenants.

        DELIBERATELY NOT tenant-scoped: this is the lookup that establishes the tenant
        for an incoming run, so there is nothing to scope by yet.
        """
        stmt = select(job_table).where(job_table.c.token_hash == token_hash)
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().one_or_none()
        return None if row is None else _load_job(row)

    async def get(self, tenant_id: TenantId, job_id: str) -> EvalJobRecord | None:
        """Fetch one job by id within the tenant scope, or None."""
        stmt = require_tenant(select(job_table), tenant_id, job_table).where(
            job_table.c.job_id == job_id
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().one_or_none()
        return None if row is None else _load_job(row)

    async def get_for_experiment(
        self, tenant_id: TenantId, experiment_id: str
    ) -> EvalJobRecord | None:
        """Fetch the still-open job for one experiment within the tenant scope."""
        stmt = (
            require_tenant(select(job_table), tenant_id, job_table)
            .where(
                job_table.c.experiment_id == experiment_id,
                job_table.c.status == EvalJobStatus.ISSUED.value,
            )
            .order_by(job_table.c.issued_at.desc())
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().first()
        return None if row is None else _load_job(row)

    async def mark_reported(self, tenant_id: TenantId, job_id: str) -> None:
        """Close a job, exactly once.

        The status guard is in the WHERE clause rather than a read-then-write: two
        results arriving at once would both pass a check done in Python, and the second
        would silently overwrite the first comparison.
        """
        stmt = (
            require_tenant(update(job_table), tenant_id, job_table)
            .where(
                job_table.c.job_id == job_id,
                job_table.c.status == EvalJobStatus.ISSUED.value,
            )
            .values(status=EvalJobStatus.REPORTED.value)
        )
        async with self._sessions.begin() as session:
            await session.execute(stmt)


EvalRepoBindingRepository.register(PgEvalRepoBindingRepository)
EvalJobRepository.register(PgEvalJobRepository)
