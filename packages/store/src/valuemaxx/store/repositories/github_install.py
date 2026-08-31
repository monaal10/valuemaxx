"""PgGithubInstallRepository — the repositories a tenant's App installation covers.

Fulfils :class:`~valuemaxx.core.eval.GithubInstallRepository` as a virtual subclass.

One method is deliberately NOT tenant-scoped: :meth:`resolve_tenant` maps an
installation id to the tenant that linked it. A GitHub webhook arrives with no tenant —
GitHub does not know about them — so that is the lookup which establishes one. It is not
declared on the core port, because every method there takes ``tenant_id`` first and a
lookup whose purpose is to FIND the tenant cannot.

Resolving by repository NAME stays scoped: a name is not a credential, and a global
lookup would let one tenant learn which repositories another has installed.

No installation token is stored. The installation id is a public identifier; a token is
minted from it per use and never persisted.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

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

    async def resolve_tenant(self, installation_id: str) -> TenantId | None:
        """Find the tenant that linked ``installation_id``, or None.

        DELIBERATELY NOT tenant-scoped: an inbound GitHub webhook has no tenant, so this
        is how it acquires one. An installation nobody linked resolves to nobody, and
        the delivery is dropped with a reason rather than guessed at.
        """
        stmt = select(install_table.c.tenant_id).where(
            install_table.c.installation_id == installation_id
        )
        async with self._sessions() as session:
            row = (await session.execute(stmt)).first()
        return None if row is None else cast("TenantId", row[0])


GithubInstallRepository.register(PgGithubInstallRepository)
