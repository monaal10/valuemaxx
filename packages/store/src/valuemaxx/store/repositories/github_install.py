"""PgGithubInstallRepository — the repositories a tenant's App installation covers.

Fulfils :class:`~valuemaxx.core.eval.GithubInstallRepository` as a virtual subclass.

Every method is tenant-scoped. Unlike the eval-job and binding lookups there is no
cross-tenant resolve here, and there should not be: a repository name is not a
credential and resolving one globally would let any tenant learn which repositories
another has installed.

No installation token is stored. The installation id is a public identifier; a token is
minted from it per use and never persisted.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select
from valuemaxx.core.eval.customer_eval import GithubInstalledRepo
from valuemaxx.core.eval.repositories import GithubInstallRepository
from valuemaxx.store.mappers import as_utc
from valuemaxx.store.repositories._base import BaseRepository, as_row, upsert_stmt
from valuemaxx.store.tables import github_installed_repo as install_table

if TYPE_CHECKING:
    from valuemaxx.core.ids import TenantId


def _load(raw: object) -> GithubInstalledRepo:
    row = as_row(raw)  # type: ignore[arg-type]
    # SQLite hands back naive datetimes where Postgres keeps the zone; core forbids them.
    return GithubInstalledRepo.model_validate(
        {**row, "installed_at": as_utc(row["installed_at"])}, strict=False
    )


class PgGithubInstallRepository(BaseRepository):
    """Async persistence for the repositories an installation covers."""

    async def upsert(self, tenant_id: TenantId, repo: GithubInstalledRepo) -> None:
        """Record one installed repository; re-recording the same one updates in place."""
        values: dict[str, object] = {
            "repository": repo.repository,
            "tenant_id": tenant_id,
            "repository_id": repo.repository_id,
            "default_branch": repo.default_branch,
            "installation_id": repo.installation_id,
            "installed_at": repo.installed_at,
        }
        async with self._sessions.begin() as session:
            await session.execute(
                upsert_stmt(session, install_table, values, ["tenant_id", "repository"])
            )

    async def get_by_name(self, tenant_id: TenantId, repository: str) -> GithubInstalledRepo | None:
        """Resolve ``owner/name`` within the tenant scope, or None if never installed."""
        stmt = select(install_table).where(
            install_table.c.tenant_id == tenant_id,
            install_table.c.repository == repository,
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).mappings().one_or_none()
        return None if row is None else _load(row)


GithubInstallRepository.register(PgGithubInstallRepository)
