"""Eval repository ABCs — tenant_id first (§3.2)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from valuemaxx.core.eval.customer_eval import (
        EvalJobRecord,
        EvalRepoBinding,
        GithubInstalledRepo,
    )
    from valuemaxx.core.eval.models import EvalDataset, EvalRecommendation
    from valuemaxx.core.ids import TenantId


class EvalDatasetRepository(ABC):
    """Persistence for versioned eval datasets."""

    @abstractmethod
    def upsert(self, tenant_id: TenantId, dataset: EvalDataset) -> None:
        """Insert or update an eval dataset (idempotent on id+version)."""

    @abstractmethod
    def get(self, tenant_id: TenantId, dataset_id: str) -> EvalDataset | None:
        """Fetch the latest version of a dataset by id, or None."""


class EvalRecommendationRepository(ABC):
    """Persistence for eval recommendations."""

    @abstractmethod
    def upsert(self, tenant_id: TenantId, recommendation: EvalRecommendation) -> None:
        """Insert or update a recommendation."""

    @abstractmethod
    def list_for_incumbent(
        self, tenant_id: TenantId, incumbent_model: str
    ) -> Sequence[EvalRecommendation]:
        """List recommendations evaluated against an incumbent model."""


__all__ = ["EvalDatasetRepository", "EvalRecommendationRepository"]


class EvalRepoBindingRepository(ABC):
    """Persistence for the repository and command a call site's evals run from.

    The cross-tenant discovery lookup (resolve a GitHub repository id to its binding)
    is deliberately NOT declared here. Every method on a core repository port takes
    ``tenant_id`` first — a frozen invariant — and a lookup whose whole purpose is to
    ESTABLISH the tenant cannot. It lives on the concrete implementation instead, the
    same way the connection repository's inbound-token lookup does.
    """

    @abstractmethod
    def upsert(self, tenant_id: TenantId, binding: EvalRepoBinding) -> None:
        """Insert or replace the binding for one call site."""

    @abstractmethod
    def get_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> EvalRepoBinding | None:
        """Fetch the binding for one call site, or None when evals were never wired."""


class GithubInstallRepository(ABC):
    """Which repositories a tenant's GitHub App installation covers."""

    @abstractmethod
    def upsert(self, tenant_id: TenantId, repo: GithubInstalledRepo) -> None:
        """Record one installed repository. Re-recording the same one is a no-op."""

    @abstractmethod
    def get_by_name(self, tenant_id: TenantId, repository: str) -> GithubInstalledRepo | None:
        """Resolve ``owner/name`` to what the installation reported, or None."""


class EvalJobRepository(ABC):
    """Persistence for dispatched eval jobs.

    As with :class:`EvalRepoBindingRepository`, the cross-tenant lookup that resolves a
    presented token to its job is not declared here: it establishes the tenant, so it
    cannot take one. Everything on this port is scoped, because a tenant must not be
    able to read or close another's job by guessing an id.
    """

    @abstractmethod
    def insert(self, tenant_id: TenantId, job: EvalJobRecord) -> None:
        """Record a newly dispatched job."""

    @abstractmethod
    def get(self, tenant_id: TenantId, job_id: str) -> EvalJobRecord | None:
        """Fetch one job by id, or None."""

    @abstractmethod
    def get_for_experiment(self, tenant_id: TenantId, experiment_id: str) -> EvalJobRecord | None:
        """Fetch the open job for one experiment, or None."""

    @abstractmethod
    def mark_reported(self, tenant_id: TenantId, job_id: str) -> None:
        """Close a job. A job may be reported exactly once."""
