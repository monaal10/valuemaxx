"""Sync->async store bridge — drive the async store from sync capability handlers.

The store repositories are async SQLAlchemy; capability handlers (and the FastAPI
projection that calls them) invoke their handler **synchronously**. This bridge
closes that gap without leaking async into the framework-free logic packages: a
:class:`~anyio.from_thread.BlockingPortal` runs a dedicated event loop in its own
thread, the async engine + sessionmaker + concrete repositories are built **on that
loop**, and every sync repository call is forwarded into the portal and blocks the
caller until the coroutine completes.

Keeping the engine and all its calls on one loop is mandatory: an ``aiosqlite`` /
``asyncpg`` connection is bound to the loop that created it, so the portal owns the
engine's entire lifecycle. The sync wrappers (:class:`SyncCostEventRepository`) are
real :class:`~valuemaxx.core.repositories.CostEventRepository` subclasses, so they
satisfy the synchronous core ABC the capture/metrics runtimes expect.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Self

from anyio.from_thread import BlockingPortal, start_blocking_portal
from typing_extensions import override
from valuemaxx.core.eval.repositories import (
    EvalDatasetRepository,
    EvalJobRepository,
    EvalRecommendationRepository,
    EvalRepoBindingRepository,
    GithubInstallRepository,
)
from valuemaxx.core.optimization_repositories import (
    BaselineRepository,
    DeploymentRepository,
    ExperimentRepository,
    FindingRepository,
    FrontierRepository,
    OptimizationCycleRepository,
    OptimizationPolicyRepository,
)
from valuemaxx.core.repositories import (
    CostEventRepository,
    OutcomeEventRepository,
    RawRecordRepository,
    ReviewQueue,
    RunRepository,
)
from valuemaxx.store.engine import create_engine, create_sessionmaker
from valuemaxx.store.migrations_api import upgrade_to_head
from valuemaxx.store.repositories import (
    PgBaselineRepository,
    PgConnectionRepository,
    PgCostEventRepository,
    PgDeploymentRepository,
    PgEntityAliasRepository,
    PgEvalDatasetRepository,
    PgEvalJobRepository,
    PgEvalRecommendationRepository,
    PgEvalRepoBindingRepository,
    PgExperimentRepository,
    PgFindingRepository,
    PgFrontierRepository,
    PgGithubInstallRepository,
    PgIngestKeyRepository,
    PgOptimizationCycleRepository,
    PgOptimizationPolicyRepository,
    PgOutcomeEventRepository,
    PgProviderKeyRepository,
    PgRawRecordRepository,
    PgReviewQueue,
    PgRunRepository,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from contextlib import AbstractContextManager
    from datetime import datetime
    from types import TracebackType

    from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
    from valuemaxx.core.alias import EntityAlias
    from valuemaxx.core.connection import ConnectionRecord
    from valuemaxx.core.cost import CostEvent
    from valuemaxx.core.eval import EvalJobRecord, EvalRepoBinding, GithubInstalledRepo
    from valuemaxx.core.eval.models import EvalDataset, EvalRecommendation
    from valuemaxx.core.ids import OutcomeEventId, RunId, TenantId
    from valuemaxx.core.optimization import (
        CallSiteBaseline,
        FrontierEntry,
        LinterFinding,
        OptimizationControlPolicy,
        OptimizationCycle,
        OptimizationDeployment,
        OptimizationExperiment,
    )
    from valuemaxx.core.outcome import OutcomeEvent
    from valuemaxx.core.run import Run


class StoreBridge:
    """Owns a blocking portal + the async store, exposing sync repositories.

    Build with :meth:`open`; the engine, sessionmaker, and concrete async
    repositories are created on the portal's event loop. Migrations run first
    (synchronously, via the sync alembic runner) so the schema exists before any
    async repository call. Always :meth:`close` (or use as a context manager) to
    dispose the engine on its own loop and stop the portal.
    """

    def __init__(
        self,
        portal_cm: AbstractContextManager[BlockingPortal],
        portal: BlockingPortal,
        engine: AsyncEngine,
        sessions: async_sessionmaker[AsyncSession],
    ) -> None:
        self._portal_cm = portal_cm
        self._portal = portal
        self._engine = engine
        self._sessions = sessions
        self._cost_events = PgCostEventRepository(sessions)
        self._outcome_events = PgOutcomeEventRepository(sessions)
        self._runs = PgRunRepository(sessions)
        self._aliases = PgEntityAliasRepository(sessions)
        self._ingest_keys = PgIngestKeyRepository(sessions)
        self._connections = PgConnectionRepository(sessions)
        self._provider_keys = PgProviderKeyRepository(sessions)
        self._review_queue = PgReviewQueue(sessions)
        self._raw_records = PgRawRecordRepository(sessions)
        self._eval_datasets = PgEvalDatasetRepository(sessions)
        self._eval_bindings = PgEvalRepoBindingRepository(sessions)
        self._eval_jobs = PgEvalJobRepository(sessions)
        self._github_installs = PgGithubInstallRepository(sessions)
        self._eval_recommendations = PgEvalRecommendationRepository(sessions)
        self._optimization_baselines = PgBaselineRepository(sessions)
        self._optimization_findings = PgFindingRepository(sessions)
        self._optimization_frontier = PgFrontierRepository(sessions)
        self._optimization_experiments = PgExperimentRepository(sessions)
        self._optimization_deployments = PgDeploymentRepository(sessions)
        self._optimization_policies = PgOptimizationPolicyRepository(sessions)
        self._optimization_cycles = PgOptimizationCycleRepository(sessions)

    @classmethod
    def open(cls, database_url: str, *, run_migrations: bool = True) -> StoreBridge:
        """Open a bridge over ``database_url``: run migrations, build the async store.

        Migrations apply on the (synchronous) alembic runner before the async engine
        is built, so the schema is present for the first repository call. The portal
        is started and the engine/sessionmaker are constructed on its loop.
        """
        if run_migrations:
            upgrade_to_head(database_url)
        portal_cm = start_blocking_portal()
        portal = portal_cm.__enter__()
        try:
            engine = portal.call(_build_engine, database_url)
        except BaseException:
            portal_cm.__exit__(None, None, None)
            raise
        sessions = create_sessionmaker(engine)
        return cls(portal_cm, portal, engine, sessions)

    @property
    def portal(self) -> BlockingPortal:
        """The portal every async repository call is forwarded through.

        Exposed so a sync capability handler can reach a repository the bridge does
        not wrap in a Sync* facade — the credential repositories, whose call shapes
        are one-offs rather than the CRUD the facades cover.
        """
        return self._portal

    @property
    def connections(self) -> PgConnectionRepository:
        """Inbound third-party connections. Async: the webhook door calls it from
        the request loop, where it resolves a token hash to a tenant."""
        return self._connections

    @property
    def ingest_keys(self) -> PgIngestKeyRepository:
        """Issued ingest keys. Async: the resolver calls it from the request loop."""
        return self._ingest_keys

    @property
    def provider_keys(self) -> PgProviderKeyRepository:
        """A tenant's stored provider credentials, still sealed."""
        return self._provider_keys

    @property
    def cost_events(self) -> SyncCostEventRepository:
        """A synchronous :class:`~valuemaxx.core.repositories.CostEventRepository`."""
        return SyncCostEventRepository(self._portal, self._cost_events)

    @property
    def outcome_events(self) -> SyncOutcomeEventRepository:
        """A synchronous :class:`~valuemaxx.core.repositories.OutcomeEventRepository`."""
        return SyncOutcomeEventRepository(self._portal, self._outcome_events)

    @property
    def runs(self) -> SyncRunRepository:
        """A synchronous :class:`~valuemaxx.core.repositories.RunRepository`.

        The metrics executor uses this to resolve a cost event's ``run_id`` to its
        ``Run.agent_name`` when a metric groups cost by ``agent_name``.
        """
        return SyncRunRepository(self._portal, self._runs)

    def list_aliases(self, tenant_id: TenantId) -> Sequence[EntityAlias]:
        """Every alias in the tenant, read synchronously through the portal.

        The metrics executor is sync and takes aliases as a plain sequence, so the
        composition root needs a sync read even though `aliases` itself is async
        for the request-loop route.
        """
        return self._portal.call(self._aliases.list_all, tenant_id)

    @property
    def aliases(self) -> PgEntityAliasRepository:
        """The ASYNC alias repository, unwrapped.

        Every other accessor here hands back a sync facade because its caller is
        sync capability-handler code. The alias route is an async FastAPI handler
        running on the request loop, so it awaits this directly — routing it through
        the blocking portal would park a request thread for no reason.
        """
        return self._aliases

    @property
    def review_queue(self) -> SyncReviewQueue:
        """A synchronous :class:`~valuemaxx.core.repositories.ReviewQueue`.

        The attribution cascade writes candidate/likely bindings here for a human to
        confirm; ``list_review_queue`` reads exactly what it wrote.
        """
        return SyncReviewQueue(self._portal, self._review_queue)

    @property
    def raw_records(self) -> SyncRawRecordRepository:
        """A synchronous raw-record repository (the replay corpus)."""
        return SyncRawRecordRepository(self._portal, self._raw_records)

    @property
    def eval_datasets(self) -> SyncEvalDatasetRepository:
        """A synchronous eval-dataset repository (the funnel's case store)."""
        return SyncEvalDatasetRepository(self._portal, self._eval_datasets)

    @property
    def eval_bindings(self) -> SyncEvalRepoBindingRepository:
        """A synchronous repository of which repo a call site's evals run from."""
        return SyncEvalRepoBindingRepository(self._portal, self._eval_bindings)

    @property
    def eval_jobs(self) -> SyncEvalJobRepository:
        """A synchronous repository of dispatched eval jobs."""
        return SyncEvalJobRepository(self._portal, self._eval_jobs)

    @property
    def github_installs(self) -> SyncGithubInstallRepository:
        """A synchronous repository of what a GitHub App installation covers."""
        return SyncGithubInstallRepository(self._portal, self._github_installs)

    @property
    def eval_recommendations(self) -> SyncEvalRecommendationRepository:
        """A synchronous eval-recommendation repository (what `get_recommendation` reads)."""
        return SyncEvalRecommendationRepository(self._portal, self._eval_recommendations)

    @property
    def optimization_baselines(self) -> SyncBaselineRepository:
        """Synchronous retained baseline history."""
        return SyncBaselineRepository(self._portal, self._optimization_baselines)

    @property
    def optimization_findings(self) -> SyncFindingRepository:
        """Synchronous structural linter findings."""
        return SyncFindingRepository(self._portal, self._optimization_findings)

    @property
    def optimization_frontier(self) -> SyncFrontierRepository:
        """Synchronous current evidence-frontier projection."""
        return SyncFrontierRepository(self._portal, self._optimization_frontier)

    @property
    def optimization_experiments(self) -> SyncExperimentRepository:
        """Synchronous retained experiment history."""
        return SyncExperimentRepository(self._portal, self._optimization_experiments)

    @property
    def optimization_deployments(self) -> SyncDeploymentRepository:
        """Synchronous authorized production deployments."""
        return SyncDeploymentRepository(self._portal, self._optimization_deployments)

    @property
    def optimization_policies(self) -> SyncOptimizationPolicyRepository:
        """Synchronous continuous-control policies."""
        return SyncOptimizationPolicyRepository(self._portal, self._optimization_policies)

    @property
    def optimization_cycles(self) -> SyncOptimizationCycleRepository:
        """Synchronous retained continuous-control decisions and experiment runs."""
        return SyncOptimizationCycleRepository(self._portal, self._optimization_cycles)

    def close(self) -> None:
        """Dispose the engine on the portal's loop, then stop the portal."""
        try:
            self._portal.call(self._engine.dispose)
        finally:
            self._portal_cm.__exit__(None, None, None)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


async def _build_engine(database_url: str) -> AsyncEngine:
    """Create the async engine on the portal's event loop (connections bind to it)."""
    return create_engine(database_url)


class SyncCostEventRepository(CostEventRepository):
    """Sync facade over the async :class:`PgCostEventRepository`, via the portal.

    Every method forwards the corresponding async repository coroutine into the
    portal and blocks until it completes, so this satisfies the synchronous core
    :class:`~valuemaxx.core.repositories.CostEventRepository` ABC that the
    capture/metrics runtimes are typed against.
    """

    def __init__(self, portal: BlockingPortal, repo: PgCostEventRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, event: CostEvent) -> None:
        self._portal.call(self._repo.upsert, tenant_id, event)

    @override
    def list_for_run(self, tenant_id: TenantId, run_id: RunId) -> Sequence[CostEvent]:
        return self._portal.call(self._repo.list_for_run, tenant_id, run_id)

    def count_by_variant(self, tenant_id: TenantId, experiment: str) -> dict[str, int]:
        """Count what the gateway served per arm. Not on the core port: it is an
        optimization-specific read, and the port stays the capture/metrics contract."""
        return self._portal.call(self._repo.count_by_variant, tenant_id, experiment)

    @override
    def list_in_window(
        self, tenant_id: TenantId, start: datetime, end: datetime
    ) -> Sequence[CostEvent]:
        return self._portal.call(self._repo.list_in_window, tenant_id, start, end)


class SyncOutcomeEventRepository(OutcomeEventRepository):
    """Sync facade over the async :class:`PgOutcomeEventRepository`, via the portal."""

    def __init__(self, portal: BlockingPortal, repo: PgOutcomeEventRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, event: OutcomeEvent) -> None:
        self._portal.call(self._repo.upsert, tenant_id, event)

    @override
    def get(self, tenant_id: TenantId, outcome_id: OutcomeEventId) -> OutcomeEvent | None:
        return self._portal.call(self._repo.get, tenant_id, outcome_id)

    @override
    def list_in_window(
        self, tenant_id: TenantId, start: datetime, end: datetime
    ) -> Sequence[OutcomeEvent]:
        """Outcomes in [start, end) — the metrics executor's denominator candidates."""
        return self._portal.call(self._repo.list_in_window, tenant_id, start, end)

    @override
    def retract(self, tenant_id: TenantId, outcome_id: OutcomeEventId) -> None:
        self._portal.call(self._repo.retract, tenant_id, outcome_id)

    @override
    def list_unbound(self, tenant_id: TenantId) -> Sequence[OutcomeEvent]:
        return self._portal.call(self._repo.list_unbound, tenant_id)


class SyncRunRepository(RunRepository):
    """Sync facade over the async :class:`PgRunRepository`, via the portal.

    Every method forwards the corresponding async repository coroutine into the
    portal and blocks until it completes, so this satisfies the synchronous core
    :class:`~valuemaxx.core.repositories.RunRepository` ABC the metrics executor
    uses to resolve a run's ``agent_name`` for cost-by-agent grouping.
    """

    def __init__(self, portal: BlockingPortal, repo: PgRunRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, run: Run) -> None:
        self._portal.call(self._repo.upsert, tenant_id, run)

    @override
    def get(self, tenant_id: TenantId, run_id: RunId) -> Run | None:
        return self._portal.call(self._repo.get, tenant_id, run_id)

    @override
    def list_by_entity(self, tenant_id: TenantId, entity_key: tuple[str, str]) -> Sequence[Run]:
        return self._portal.call(self._repo.list_by_entity, tenant_id, entity_key)


class SyncReviewQueue(ReviewQueue):
    """Sync facade over the async :class:`PgReviewQueue`, via the portal.

    Same portal-forwarding shape as the other facades: the attribution cascade is a
    synchronous core API, so the async repository is driven through the blocking
    portal and this satisfies the synchronous ``ReviewQueue`` ABC.
    """

    def __init__(self, portal: BlockingPortal, repo: PgReviewQueue) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def enqueue(self, tenant_id: TenantId, item: object) -> None:
        self._portal.call(self._repo.enqueue, tenant_id, item)

    @override
    def list_pending(self, tenant_id: TenantId) -> Sequence[object]:
        return self._portal.call(self._repo.list_pending, tenant_id)


class SyncRawRecordRepository(RawRecordRepository):
    """Sync facade over the async raw-record repo, via the portal."""

    def __init__(self, portal: BlockingPortal, repo: PgRawRecordRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def put(
        self,
        tenant_id: TenantId,
        record_id: str,
        payload: object,
        entity_keys: frozenset[tuple[str, str]],
    ) -> None:
        self._portal.call(self._repo.put, tenant_id, record_id, payload, entity_keys)

    @override
    def get(self, tenant_id: TenantId, record_id: str) -> object | None:
        return self._portal.call(self._repo.get, tenant_id, record_id)

    @override
    def list_recent(self, tenant_id: TenantId, limit: int) -> Sequence[tuple[str, object]]:
        return self._portal.call(self._repo.list_recent, tenant_id, limit)

    @override
    def erase_by_entity(self, tenant_id: TenantId, entity_key: tuple[str, str]) -> int:
        return self._portal.call(self._repo.erase_by_entity, tenant_id, entity_key)


class SyncEvalDatasetRepository(EvalDatasetRepository):
    """Sync facade over the async eval-dataset repo, via the portal."""

    def __init__(self, portal: BlockingPortal, repo: PgEvalDatasetRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, dataset: EvalDataset) -> None:
        self._portal.call(self._repo.upsert, tenant_id, dataset)

    @override
    def get(self, tenant_id: TenantId, dataset_id: str) -> EvalDataset | None:
        return self._portal.call(self._repo.get, tenant_id, dataset_id)


class SyncEvalRepoBindingRepository(EvalRepoBindingRepository):
    """Sync facade over the async eval-binding repo, via the portal.

    Carries ``resolve_by_repository_id`` even though the core port does not declare it:
    that lookup establishes the tenant, so it cannot take one, and the frozen
    tenant-first invariant on core ports is not something to carve an exemption into.
    """

    def __init__(self, portal: BlockingPortal, repo: PgEvalRepoBindingRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, binding: EvalRepoBinding) -> None:
        self._portal.call(self._repo.upsert, tenant_id, binding)

    @override
    def get_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> EvalRepoBinding | None:
        return self._portal.call(self._repo.get_for_call_site, tenant_id, call_site_id)

    def resolve_by_repository_id(self, repository_id: str) -> EvalRepoBinding | None:
        """Resolve a GitHub repository id to its binding, across tenants."""
        return self._portal.call(self._repo.resolve_by_repository_id, repository_id)


class SyncEvalJobRepository(EvalJobRepository):
    """Sync facade over the async eval-job repo, via the portal."""

    def __init__(self, portal: BlockingPortal, repo: PgEvalJobRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def insert(self, tenant_id: TenantId, job: EvalJobRecord) -> None:
        self._portal.call(self._repo.insert, tenant_id, job)

    @override
    def get(self, tenant_id: TenantId, job_id: str) -> EvalJobRecord | None:
        return self._portal.call(self._repo.get, tenant_id, job_id)

    @override
    def get_for_experiment(self, tenant_id: TenantId, experiment_id: str) -> EvalJobRecord | None:
        return self._portal.call(self._repo.get_for_experiment, tenant_id, experiment_id)

    @override
    def mark_reported(self, tenant_id: TenantId, job_id: str) -> None:
        self._portal.call(self._repo.mark_reported, tenant_id, job_id)

    def resolve_by_token_hash(self, token_hash: str) -> EvalJobRecord | None:
        """Resolve a presented token's hash to its job, across tenants."""
        return self._portal.call(self._repo.resolve_by_token_hash, token_hash)


class SyncGithubInstallRepository(GithubInstallRepository):
    """Sync facade over the async GitHub-installation repo, via the portal."""

    def __init__(self, portal: BlockingPortal, repo: PgGithubInstallRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, repo: GithubInstalledRepo) -> None:
        self._portal.call(self._repo.upsert, tenant_id, repo)

    @override
    def get_by_name(self, tenant_id: TenantId, repository: str) -> GithubInstalledRepo | None:
        return self._portal.call(self._repo.get_by_name, tenant_id, repository)

    def resolve_tenant(self, installation_id: str) -> TenantId | None:
        """Find the tenant that linked an installation. Not on the core port: it
        establishes the tenant, so it cannot take one."""
        return self._portal.call(self._repo.resolve_tenant, installation_id)


class SyncEvalRecommendationRepository(EvalRecommendationRepository):
    """Sync facade over the async eval-recommendation repo, via the portal."""

    def __init__(self, portal: BlockingPortal, repo: PgEvalRecommendationRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, recommendation: EvalRecommendation) -> None:
        self._portal.call(self._repo.upsert, tenant_id, recommendation)

    @override
    def list_for_incumbent(
        self, tenant_id: TenantId, incumbent_model: str
    ) -> Sequence[EvalRecommendation]:
        return self._portal.call(self._repo.list_for_incumbent, tenant_id, incumbent_model)


class SyncBaselineRepository(BaselineRepository):
    """Sync facade over retained optimization baselines."""

    def __init__(self, portal: BlockingPortal, repo: PgBaselineRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, baseline: CallSiteBaseline) -> None:
        self._portal.call(self._repo.upsert, tenant_id, baseline)

    @override
    def list_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[CallSiteBaseline]:
        return self._portal.call(self._repo.list_for_call_site, tenant_id, call_site_id)


class SyncFindingRepository(FindingRepository):
    """Sync facade over structural optimization findings."""

    def __init__(self, portal: BlockingPortal, repo: PgFindingRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, finding: LinterFinding) -> None:
        self._portal.call(self._repo.upsert, tenant_id, finding)

    @override
    def list_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> Sequence[LinterFinding]:
        return self._portal.call(self._repo.list_for_call_site, tenant_id, call_site_id)


class SyncFrontierRepository(FrontierRepository):
    """Sync facade over the replaceable optimization frontier."""

    def __init__(self, portal: BlockingPortal, repo: PgFrontierRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def replace_for_call_site(
        self,
        tenant_id: TenantId,
        call_site_id: str,
        entries: Sequence[FrontierEntry],
    ) -> None:
        self._portal.call(
            self._repo.replace_for_call_site,
            tenant_id,
            call_site_id,
            entries,
        )

    @override
    def list_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> Sequence[FrontierEntry]:
        return self._portal.call(self._repo.list_for_call_site, tenant_id, call_site_id)


class SyncExperimentRepository(ExperimentRepository):
    """Sync facade over exclusive optimization experiments."""

    def __init__(self, portal: BlockingPortal, repo: PgExperimentRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, experiment: OptimizationExperiment) -> None:
        self._portal.call(self._repo.upsert, tenant_id, experiment)

    @override
    def list_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[OptimizationExperiment]:
        return self._portal.call(self._repo.list_for_call_site, tenant_id, call_site_id)


class SyncDeploymentRepository(DeploymentRepository):
    """Sync facade over authorized optimization deployments."""

    def __init__(self, portal: BlockingPortal, repo: PgDeploymentRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, deployment: OptimizationDeployment) -> None:
        self._portal.call(self._repo.upsert, tenant_id, deployment)

    @override
    def get_active(self, tenant_id: TenantId, call_site_id: str) -> OptimizationDeployment | None:
        return self._portal.call(self._repo.get_active, tenant_id, call_site_id)

    @override
    def list_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[OptimizationDeployment]:
        return self._portal.call(self._repo.list_for_call_site, tenant_id, call_site_id)


class SyncOptimizationPolicyRepository(OptimizationPolicyRepository):
    """Sync facade over one continuous-control policy per call site."""

    def __init__(self, portal: BlockingPortal, repo: PgOptimizationPolicyRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, policy: OptimizationControlPolicy) -> None:
        self._portal.call(self._repo.upsert, tenant_id, policy)

    @override
    def get_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> OptimizationControlPolicy | None:
        return self._portal.call(self._repo.get_for_call_site, tenant_id, call_site_id)

    @override
    def list_for_tenant(self, tenant_id: TenantId) -> Sequence[OptimizationControlPolicy]:
        return self._portal.call(self._repo.list_for_tenant, tenant_id)


class SyncOptimizationCycleRepository(OptimizationCycleRepository):
    """Sync facade over retained continuous optimization cycle history."""

    def __init__(self, portal: BlockingPortal, repo: PgOptimizationCycleRepository) -> None:
        self._portal = portal
        self._repo = repo

    @override
    def upsert(self, tenant_id: TenantId, cycle: OptimizationCycle) -> None:
        self._portal.call(self._repo.upsert, tenant_id, cycle)

    @override
    def get_latest(self, tenant_id: TenantId, call_site_id: str) -> OptimizationCycle | None:
        return self._portal.call(self._repo.get_latest, tenant_id, call_site_id)

    @override
    def list_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[OptimizationCycle]:
        return self._portal.call(self._repo.list_for_call_site, tenant_id, call_site_id)


__all__ = [
    "StoreBridge",
    "SyncBaselineRepository",
    "SyncCostEventRepository",
    "SyncDeploymentRepository",
    "SyncEvalDatasetRepository",
    "SyncEvalRecommendationRepository",
    "SyncExperimentRepository",
    "SyncFindingRepository",
    "SyncFrontierRepository",
    "SyncOptimizationCycleRepository",
    "SyncOptimizationPolicyRepository",
    "SyncOutcomeEventRepository",
    "SyncRawRecordRepository",
    "SyncReviewQueue",
    "SyncRunRepository",
]


class SyncConnectionStore:
    """Sync facade over the async connection repository.

    Capability handlers are sync and the repository is async, the same split every
    other runtime here bridges. The inbound webhook door does NOT use this: it is
    already on the request loop and calls the async repository directly.
    """

    def __init__(self, portal: BlockingPortal, repo: PgConnectionRepository) -> None:
        self._portal = portal
        self._repo = repo

    def append(self, record: ConnectionRecord) -> None:
        self._portal.call(self._repo.append, record)

    def list_for_tenant(self, tenant_id: TenantId) -> Sequence[ConnectionRecord]:
        return self._portal.call(self._repo.list_for_tenant, tenant_id)

    def set_signing_secret(
        self, tenant_id: TenantId, connection_id: str, *, ciphertext: str, nonce: str
    ) -> None:
        self._portal.call(
            partial(
                self._repo.set_signing_secret,
                tenant_id,
                connection_id,
                ciphertext=ciphertext,
                nonce=nonce,
            )
        )

    def revoke(self, tenant_id: TenantId, connection_id: str, *, revoked_at: datetime) -> None:
        self._portal.call(
            partial(self._repo.revoke, tenant_id, connection_id, revoked_at=revoked_at)
        )
