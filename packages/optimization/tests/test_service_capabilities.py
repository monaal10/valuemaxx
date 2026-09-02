from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, cast
from uuid import UUID

import pytest
from typing_extensions import override
from valuemaxx.capabilities import Mode, Registry, Surface
from valuemaxx.core import TenantId
from valuemaxx.domain.optimization import (
    ApplicationMode,
    OptimizationControlPolicy,
    OptimizationCycle,
    OptimizationObservation,
)
from valuemaxx.domain.optimization_repositories import (
    DeploymentRepository,
    FindingRepository,
    FrontierRepository,
    OptimizationCycleRepository,
    OptimizationPolicyRepository,
)
from valuemaxx.optimization.capabilities import (
    AuthorizeDeploymentInput,
    AuthorizeDeploymentOutput,
    ConfigureContinuousOptimizationInput,
    ConfigureContinuousOptimizationOutput,
    GetActiveDeploymentInput,
    GetActiveDeploymentOutput,
    GetContinuousOptimizationStatusInput,
    GetContinuousOptimizationStatusOutput,
    GetFrontierInput,
    LintCallSiteInput,
    LintCallSiteOutput,
    OptimizationNotWiredError,
    PromptBlockInput,
    ProviderSecretRefInput,
    RunContinuousOptimizationInput,
    SearchCandidateInput,
    SearchConfigurationsInput,
    SearchConfigurationsOutput,
    StopDeploymentInput,
    StopDeploymentOutput,
    TrafficCallInput,
    bind_runtime,
    register,
)
from valuemaxx.optimization.service import OptimizationService

if TYPE_CHECKING:
    from collections.abc import Sequence

    from valuemaxx.domain.optimization import (
        FrontierEntry,
        LinterFinding,
        OptimizationDeployment,
    )

TENANT = TenantId(UUID("33333333-3333-3333-3333-333333333333"))


class Findings(FindingRepository):
    def __init__(self) -> None:
        self.rows: list[LinterFinding] = []

    @override
    def upsert(self, tenant_id: TenantId, finding: LinterFinding) -> None:
        assert tenant_id == finding.tenant_id
        self.rows.append(finding)

    @override
    def list_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> Sequence[LinterFinding]:
        return [f for f in self.rows if f.tenant_id == tenant_id and f.call_site_id == call_site_id]


class Frontiers(FrontierRepository):
    def __init__(self) -> None:
        self.rows: dict[tuple[TenantId, str], tuple[FrontierEntry, ...]] = {}

    @override
    def replace_for_call_site(
        self, tenant_id: TenantId, call_site_id: str, entries: Sequence[FrontierEntry]
    ) -> None:
        self.rows[(tenant_id, call_site_id)] = tuple(entries)

    @override
    def list_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> Sequence[FrontierEntry]:
        return self.rows.get((tenant_id, call_site_id), ())


class Deployments(DeploymentRepository):
    """History-keeping fake.

    This used to hold ONE deployment per call site, which is not what Postgres does
    and is why the stop-falls-through-to-an-older-deployment bug was invisible to
    unit tests. It now stores every row and resolves `get_active` exactly as
    PgDeploymentRepository does: newest not-stopped wins.
    """

    def __init__(self) -> None:
        self.rows: dict[tuple[TenantId, str], OptimizationDeployment] = {}

    @override
    def upsert(self, tenant_id: TenantId, deployment: OptimizationDeployment) -> None:
        self.rows[(tenant_id, deployment.id)] = deployment

    def _for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> list[OptimizationDeployment]:
        found = [
            row
            for (scope, _), row in self.rows.items()
            if scope == tenant_id and row.policy.call_site_id == call_site_id
        ]
        return sorted(found, key=lambda row: (row.authorized_at, row.id), reverse=True)

    @override
    def get_active(self, tenant_id: TenantId, call_site_id: str) -> OptimizationDeployment | None:
        live = [r for r in self._for_call_site(tenant_id, call_site_id) if not r.kill_switch_active]
        return live[0] if live else None

    @override
    def list_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[OptimizationDeployment]:
        return self._for_call_site(tenant_id, call_site_id)


class Policies(OptimizationPolicyRepository):
    def __init__(self) -> None:
        self.rows: dict[tuple[TenantId, str], OptimizationControlPolicy] = {}

    @override
    def upsert(self, tenant_id: TenantId, policy: OptimizationControlPolicy) -> None:
        self.rows[(tenant_id, policy.call_site_id)] = policy

    @override
    def get_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> OptimizationControlPolicy | None:
        return self.rows.get((tenant_id, call_site_id))

    @override
    def list_for_tenant(self, tenant_id: TenantId) -> Sequence[OptimizationControlPolicy]:
        return [policy for (scope, _), policy in self.rows.items() if scope == tenant_id]


class Cycles(OptimizationCycleRepository):
    def __init__(self) -> None:
        self.rows: list[OptimizationCycle] = []

    @override
    def upsert(self, tenant_id: TenantId, cycle: OptimizationCycle) -> None:
        self.rows = [row for row in self.rows if row.id != cycle.id]
        self.rows.append(cycle)

    @override
    def get_latest(self, tenant_id: TenantId, call_site_id: str) -> OptimizationCycle | None:
        rows = self.list_for_call_site(tenant_id, call_site_id)
        return rows[-1] if rows else None

    @override
    def list_for_call_site(
        self, tenant_id: TenantId, call_site_id: str
    ) -> Sequence[OptimizationCycle]:
        return [
            row
            for row in self.rows
            if row.tenant_id == tenant_id and row.call_site_id == call_site_id
        ]


def _wired(
    *,
    now: datetime = datetime(2026, 8, 27, tzinfo=UTC),
    event_count: int = 0,
) -> tuple[Registry, Findings, Frontiers, Deployments]:
    findings, frontiers, deployments = Findings(), Frontiers(), Deployments()
    policies, cycles = Policies(), Cycles()
    registry = Registry()
    register(registry)
    bind_runtime(
        registry,
        OptimizationService(
            findings=findings,
            frontiers=frontiers,
            deployments=deployments,
            policies=policies,
            cycles=cycles,
            observe=lambda _tenant, _policy, at: OptimizationObservation(
                event_count=event_count,
                priced_event_count=0,
                total_cost_usd=None,
                cost_complete=False,
                latency_sample_count=0,
                cache_read_tokens=0,
                total_input_tokens=0,
                observed_at=at,
            ),
            clock=lambda: now,
            count_call_site_events=lambda _tenant, _site: event_count,
            cycle_id=lambda: "cycle-1",
        ),
    )
    return registry, findings, frontiers, deployments


def test_registers_lint_search_and_frontier_on_all_request_surfaces() -> None:
    registry = Registry()
    register(registry)
    assert {spec.name for spec in registry.all()} == {
        "authorize_optimization_deployment",
        "list_optimization_deployments",
        "stop_optimization_deployment",
        "configure_continuous_optimization",
        "get_continuous_optimization_status",
        "get_active_optimization_deployment",
        "lint_call_site",
        "search_configurations",
        "run_continuous_optimization",
        "get_optimization_frontier",
    }
    for spec in registry.all():
        expected_mode = (
            Mode.ASYNC_JOB if spec.name == "run_continuous_optimization" else Mode.REQUEST_RESPONSE
        )
        assert spec.mode is expected_mode
        assert spec.surfaces == Surface.API | Surface.MCP | Surface.CLI
        assert spec.examples


def test_continuous_capabilities_configure_tick_and_return_complete_status() -> None:
    registry, _, _, _ = _wired()
    configure = next(
        spec.handler for spec in registry.all() if spec.name == "configure_continuous_optimization"
    )
    configured = cast(
        "ConfigureContinuousOptimizationOutput",
        configure(
            ConfigureContinuousOptimizationInput(
                tenant_id=str(TENANT),
                call_site_id="agent.form",
                incumbent_model="deepseek-v4-pro",
                provider_key_refs=(
                    ProviderSecretRefInput(provider="deepseek", secret_ref="DEEPSEEK_API_KEY"),
                ),
            )
        ),
    )
    assert configured.policy.updated_at == datetime(2026, 8, 27, tzinfo=UTC)
    run = next(
        spec.handler for spec in registry.all() if spec.name == "run_continuous_optimization"
    )
    run(RunContinuousOptimizationInput(tenant_id=str(TENANT), call_site_id="agent.form"))
    status = next(
        spec.handler for spec in registry.all() if spec.name == "get_continuous_optimization_status"
    )
    result = cast(
        "GetContinuousOptimizationStatusOutput",
        status(
            GetContinuousOptimizationStatusInput(tenant_id=str(TENANT), call_site_id="agent.form")
        ),
    )

    assert result.configured is True
    assert result.latest_cycle is not None
    assert result.latest_cycle.decision_reason == "insufficient_new_evidence"
    assert len(result.cycles) == 1


def test_unwired_handler_raises() -> None:
    registry = Registry()
    register(registry)
    handler = next(s.handler for s in registry.all() if s.name == "get_optimization_frontier")
    with pytest.raises(OptimizationNotWiredError):
        handler(GetFrontierInput(tenant_id=str(TENANT), call_site_id="site"))


def test_lint_capability_persists_findings() -> None:
    registry, findings, _, _ = _wired()
    handler = next(s.handler for s in registry.all() if s.name == "lint_call_site")
    out = cast(
        "LintCallSiteOutput",
        handler(
            LintCallSiteInput(
                tenant_id=str(TENANT),
                call_site_id="site",
                calls=(
                    TrafficCallInput(
                        call_id="1",
                        run_id="r",
                        request_body="same",
                        blocks=(PromptBlockInput(role="system", content="stable"),),
                    ),
                    TrafficCallInput(
                        call_id="2",
                        run_id="r",
                        request_body="same",
                        blocks=(PromptBlockInput(role="system", content="stable"),),
                    ),
                ),
            ),
        ),
    )
    assert out.finding_count == 1
    assert len(findings.rows) == 1


def test_search_capability_prefilters_then_halves() -> None:
    registry, _, _, _ = _wired()
    handler = next(s.handler for s in registry.all() if s.name == "search_configurations")
    candidates = tuple(
        SearchCandidateInput(
            model=str(i),
            provider="p",
            estimated_cost=Decimal(f"0.{i + 1}"),
            scores={50: float(i), 200: float(i), 1000: float(i)},
        )
        for i in range(7)
    )
    out = cast(
        "SearchConfigurationsOutput",
        handler(
            SearchConfigurationsInput(
                tenant_id=str(TENANT),
                call_site_id="site",
                incumbent_cost=Decimal("1"),
                candidates=candidates,
            )
        ),
    )
    assert out.round_sizes == (7, 4, 2)
    assert out.survivor_models == ("6",)


def test_authorize_get_and_stop_are_separate_control_plane_operations() -> None:
    registry, _, _, deployments = _wired()
    authorize = next(
        s.handler for s in registry.all() if s.name == "authorize_optimization_deployment"
    )
    authorized = cast(
        "AuthorizeDeploymentOutput",
        authorize(
            AuthorizeDeploymentInput(
                tenant_id=str(TENANT),
                deployment_id="deploy-1",
                call_site_id="site",
                mode=ApplicationMode.APPROVE,
                policy_enabled=True,
                source_config_identity="a" * 64,
                target_model="cheap",
                target_provider="p",
                authorized_by="user-1",
                authorized_at=datetime(2026, 8, 22, tzinfo=UTC),
            )
        ),
    )
    assert authorized.authorized is True
    assert deployments.get_active(TENANT, "site") is not None

    get_active = next(
        s.handler for s in registry.all() if s.name == "get_active_optimization_deployment"
    )
    active = cast(
        "GetActiveDeploymentOutput",
        get_active(GetActiveDeploymentInput(tenant_id=str(TENANT), call_site_id="site")),
    )
    assert active.found is True
    assert active.kill_switch_active is False
    assert json.loads(active.gateway_policy_json or "") == {
        "id": "deploy-1",
        "provider": "p",
        "callSiteId": "site",
        "sourceConfigId": "a" * 64,
        "rolloutPercent": 1,
        "patch": {"model": "cheap"},
    }

    stop = next(s.handler for s in registry.all() if s.name == "stop_optimization_deployment")
    stopped = cast(
        "StopDeploymentOutput",
        stop(
            StopDeploymentInput(
                tenant_id=str(TENANT),
                call_site_id="site",
                stopped_by="user-2",
                reason="conversion dropped",
            )
        ),
    )
    assert stopped.stopped_deployment_ids == ("deploy-1",)
    assert stopped.on_baseline is True
    assert deployments.get_active(TENANT, "site") is None


def test_authorization_rejects_disabled_policy() -> None:
    registry, _, _, _ = _wired()
    authorize = next(
        s.handler for s in registry.all() if s.name == "authorize_optimization_deployment"
    )
    with pytest.raises(ValueError, match="opt-in"):
        authorize(
            AuthorizeDeploymentInput(
                tenant_id=str(TENANT),
                deployment_id="deploy-1",
                call_site_id="site",
                mode=ApplicationMode.APPROVE,
                policy_enabled=False,
                source_config_identity="a" * 64,
                target_model="cheap",
                target_provider="p",
                authorized_by="user-1",
                authorized_at=datetime(2026, 8, 22, tzinfo=UTC),
            )
        )


def _authorize(registry: Registry, deployment_id: str, at: datetime) -> None:
    handler = next(
        s.handler for s in registry.all() if s.name == "authorize_optimization_deployment"
    )
    handler(
        AuthorizeDeploymentInput(
            tenant_id=str(TENANT),
            deployment_id=deployment_id,
            call_site_id="site",
            mode=ApplicationMode.APPROVE,
            policy_enabled=True,
            source_config_identity="a" * 64,
            target_model="cheap",
            target_provider="p",
            authorized_by="user-1",
            authorized_at=at,
        )
    )


def test_stopping_returns_the_call_site_to_baseline_not_to_an_older_deployment() -> None:
    """Stop means baseline. It must not silently re-activate a previous config."""
    registry, _, _, deployments = _wired()
    first = datetime(2026, 8, 22, tzinfo=UTC)
    _authorize(registry, "deploy-1", first)
    _authorize(registry, "deploy-2", datetime(2026, 8, 23, tzinfo=UTC))
    assert deployments.get_active(TENANT, "site") is not None

    stop = next(s.handler for s in registry.all() if s.name == "stop_optimization_deployment")
    stop(
        StopDeploymentInput(
            tenant_id=str(TENANT),
            call_site_id="site",
            stopped_by="user-2",
            reason="conversion dropped",
        )
    )

    assert deployments.get_active(TENANT, "site") is None
    history = deployments.list_for_call_site(TENANT, "site")
    assert [row.id for row in history] == ["deploy-2", "deploy-1"]
    assert all(row.kill_switch_active for row in history)
    assert all(row.stop_reason == "conversion dropped" for row in history)


def test_reading_the_active_deployment_advances_the_ramp_when_both_gates_pass() -> None:
    """No scheduler exists, so the ramp advances on the read the gateway already makes."""
    registry, _, _, deployments = _wired(event_count=500)
    _authorize(registry, "deploy-1", datetime(2026, 8, 22, tzinfo=UTC))
    live = deployments.get_active(TENANT, "site")
    assert live is not None
    assert live.ramp_percentage == 1

    get_active = next(
        s.handler for s in registry.all() if s.name == "get_active_optimization_deployment"
    )
    out = cast(
        "GetActiveDeploymentOutput",
        get_active(GetActiveDeploymentInput(tenant_id=str(TENANT), call_site_id="site")),
    )
    assert out.ramp_percentage == 5
    stored = deployments.get_active(TENANT, "site")
    assert stored is not None
    assert stored.ramp_percentage == 5


def test_a_stage_that_has_not_served_its_time_does_not_advance_on_read() -> None:
    registry, _, _, _ = _wired(now=datetime(2026, 8, 22, 0, 1, tzinfo=UTC), event_count=500)
    _authorize(registry, "deploy-1", datetime(2026, 8, 22, tzinfo=UTC))
    get_active = next(
        s.handler for s in registry.all() if s.name == "get_active_optimization_deployment"
    )
    out = cast(
        "GetActiveDeploymentOutput",
        get_active(GetActiveDeploymentInput(tenant_id=str(TENANT), call_site_id="site")),
    )
    assert out.ramp_percentage == 1
