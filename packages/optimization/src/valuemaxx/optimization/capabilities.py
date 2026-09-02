"""Capability-registry projection for lint, search and frontier operations."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Final
from weakref import WeakKeyDictionary

from pydantic import BaseModel, Field
from valuemaxx.capabilities import Mode, Surface, capability
from valuemaxx.core import AtmError, TenantId
from valuemaxx.domain import ProviderKeyRef
from valuemaxx.domain.optimization import (
    ApplicationMode,
    ApplicationPolicy,
    FrontierEntry,
    OptimizationConfig,
    OptimizationControlPolicy,
    OptimizationCycle,
)
from valuemaxx.optimization.linter import PromptBlock, TrafficCall
from valuemaxx.optimization.search import SearchCandidate

if TYPE_CHECKING:
    from collections.abc import Iterable

    from valuemaxx.capabilities import Registry
    from valuemaxx.domain.optimization import OptimizationDeployment
    from valuemaxx.optimization.service import OptimizationService

_SURFACES = Surface.API | Surface.MCP | Surface.CLI


class OptimizationNotWiredError(AtmError):
    """Raised when an optimization handler has no injected service."""


class PromptBlockInput(BaseModel):
    role: str
    content: str


class TrafficCallInput(BaseModel):
    call_id: str
    run_id: str
    request_body: str
    blocks: tuple[PromptBlockInput, ...]


class LintCallSiteInput(BaseModel):
    tenant_id: str
    call_site_id: str
    calls: tuple[TrafficCallInput, ...]


class LintCallSiteOutput(BaseModel):
    finding_count: int
    finding_ids: tuple[str, ...]
    kinds: tuple[str, ...]


class SearchCandidateInput(BaseModel):
    model: str
    provider: str
    estimated_cost: Decimal = Field(ge=Decimal(0))
    scores: dict[int, float]
    reasoning_effort: str | None = None
    max_tokens: int | None = None
    cache_breakpoint: int | None = None
    history_depth: int | None = None

    def config(self) -> OptimizationConfig:
        return OptimizationConfig(
            model=self.model,
            provider=self.provider,
            reasoning_effort=self.reasoning_effort,
            max_tokens=self.max_tokens,
            cache_breakpoint=self.cache_breakpoint,
            history_depth=self.history_depth,
        )


class SearchConfigurationsInput(BaseModel):
    tenant_id: str
    call_site_id: str
    incumbent_cost: Decimal = Field(ge=Decimal(0))
    candidates: tuple[SearchCandidateInput, ...]
    minimum_savings: Decimal = Field(default=Decimal("0.05"), ge=0, le=1)


class SearchConfigurationsOutput(BaseModel):
    survivor_models: tuple[str, ...]
    round_sizes: tuple[int, ...]
    prefiltered_count: int


class GetFrontierInput(BaseModel):
    tenant_id: str
    call_site_id: str


class GetFrontierOutput(BaseModel):
    entries: tuple[FrontierEntry, ...]
    entry_count: int


class AuthorizeDeploymentInput(BaseModel):
    tenant_id: str
    deployment_id: str
    call_site_id: str
    mode: ApplicationMode
    policy_enabled: bool
    source_config_identity: str
    target_model: str
    target_provider: str
    authorized_by: str
    authorized_at: datetime
    reasoning_effort: str | None = None
    max_tokens: int | None = None
    cache_breakpoint: int | None = None
    history_depth: int | None = None


class AuthorizeDeploymentOutput(BaseModel):
    deployment_id: str
    authorized: bool
    kill_switch_active: bool


class GetActiveDeploymentInput(BaseModel):
    tenant_id: str
    call_site_id: str


class GetActiveDeploymentOutput(BaseModel):
    found: bool
    deployment_id: str | None = None
    target_model: str | None = None
    kill_switch_active: bool | None = None
    ramp_percentage: int | None = None
    gateway_policy_json: str | None = None


class StopDeploymentInput(BaseModel):
    tenant_id: str
    call_site_id: str
    stopped_by: str
    reason: str


class StopDeploymentOutput(BaseModel):
    stopped_deployment_ids: tuple[str, ...]
    on_baseline: bool


class ListDeploymentsInput(BaseModel):
    tenant_id: str
    call_site_id: str


class DeploymentHistoryEntry(BaseModel):
    deployment_id: str
    target_model: str
    target_provider: str
    ramp_percentage: int
    authorized_by: str
    authorized_at: datetime
    stopped: bool
    stopped_by: str | None = None
    stopped_at: datetime | None = None
    stop_reason: str | None = None
    active: bool


class ListDeploymentsOutput(BaseModel):
    entries: tuple[DeploymentHistoryEntry, ...]
    on_baseline: bool


STORED_SECRET_REF: Final = "vmx:stored"
"""Ask for the key this workspace saved, without naming a tenant.

A hosted customer cannot set an environment variable on our servers, so their
provider key lives encrypted in the store. The ref that reaches it carries a tenant
— and a tenant in a ref is authority to spend that customer's money, so it is
derived from the credential that authenticated the request and never read from the
body. This sentinel is how a caller asks for its own without being able to name
anyone else's.
"""

_STORED_SCHEME: Final = "vmx://"


class ProviderSecretRefInput(BaseModel):
    provider: str = Field(min_length=1)
    secret_ref: str = Field(min_length=1)


def expand_secret_refs(
    tenant: TenantId, refs: Iterable[tuple[str, str]]
) -> tuple[tuple[str, str], ...]:
    """Resolve each (provider, secret_ref) pair against the CALLING tenant.

    Three cases:

    * :data:`STORED_SECRET_REF` expands to this tenant's stored key.
    * An environment variable name passes through untouched — the self-hosted path,
      where the operator and the key's owner are the same person, must not start
      requiring the store.
    * An already-expanded ``vmx://`` ref is REFUSED, even when it names the caller's
      own tenant. Accepting one would mean tenancy came from the request body, and a
      caller who could write ``vmx://<someone-else>/openai`` into a policy could bill
      another customer's provider account for their own experiments. Refusing the
      honest spelling too removes the judgement call entirely.

    Raises:
        ValueError: a ref names a tenant explicitly.
    """
    expanded: list[tuple[str, str]] = []
    for provider, secret_ref in refs:
        if secret_ref == STORED_SECRET_REF:
            expanded.append((provider, f"{_STORED_SCHEME}{tenant}/{provider}"))
        elif secret_ref.startswith(_STORED_SCHEME):
            msg = (
                f"a stored-key reference is never taken from the request: use "
                f"{STORED_SECRET_REF!r} and the tenant is resolved from your "
                f"credential (got {secret_ref!r})"
            )
            raise ValueError(msg)
        else:
            expanded.append((provider, secret_ref))
    return tuple(expanded)


class ConfigureContinuousOptimizationInput(BaseModel):
    tenant_id: str
    call_site_id: str = Field(min_length=1)
    incumbent_model: str = Field(min_length=1)
    provider_key_refs: tuple[ProviderSecretRefInput, ...]
    enabled: bool = True
    mode: ApplicationMode = ApplicationMode.APPROVE
    minimum_new_calls: int = Field(default=20, gt=0)
    cooldown_hours: int = Field(default=168, ge=0)
    max_latency_factor: Decimal = Field(default=Decimal("1.05"), gt=Decimal(0))
    max_candidates: int = Field(default=3, gt=0, le=10)
    performance_regression_factor: Decimal = Field(default=Decimal("1.20"), gt=Decimal(1))
    criterion: str = ""
    customer_evals_enabled: bool = False


class ConfigureContinuousOptimizationOutput(BaseModel):
    policy: OptimizationControlPolicy


class RunContinuousOptimizationInput(BaseModel):
    tenant_id: str
    call_site_id: str = Field(min_length=1)
    force: bool = False


class RunContinuousOptimizationOutput(BaseModel):
    cycle: OptimizationCycle


class GetContinuousOptimizationStatusInput(BaseModel):
    tenant_id: str
    call_site_id: str = Field(min_length=1)


class GetContinuousOptimizationStatusOutput(BaseModel):
    configured: bool
    policy: OptimizationControlPolicy | None = None
    latest_cycle: OptimizationCycle | None = None
    cycles: tuple[OptimizationCycle, ...] = ()


class _Holder:
    __slots__ = ("service",)

    def __init__(self) -> None:
        self.service: OptimizationService | None = None

    def require(self) -> OptimizationService:
        if self.service is None:
            raise OptimizationNotWiredError(
                "optimization capabilities are not wired; call bind_runtime() at startup"
            )
        return self.service


_HOLDERS: WeakKeyDictionary[object, _Holder] = WeakKeyDictionary()


def register(registry: Registry) -> None:
    """Register analysis plus separately authorized deployment operations."""
    holder = _HOLDERS.setdefault(registry, _Holder())

    def lint_handler(request: LintCallSiteInput) -> LintCallSiteOutput:
        tenant = _tenant(request.tenant_id)
        calls = tuple(
            TrafficCall(
                call_id=call.call_id,
                run_id=call.run_id,
                request_body=call.request_body,
                blocks=tuple(
                    PromptBlock(role=block.role, content=block.content) for block in call.blocks
                ),
            )
            for call in request.calls
        )
        findings = holder.require().lint_call_site(
            tenant_id=tenant, call_site_id=request.call_site_id, calls=calls
        )
        return LintCallSiteOutput(
            finding_count=len(findings),
            finding_ids=tuple(finding.id for finding in findings),
            kinds=tuple(finding.kind.value for finding in findings),
        )

    def search_handler(request: SearchConfigurationsInput) -> SearchConfigurationsOutput:
        # Tenant/call-site scope rides the request even though the pure search itself
        # has no persistence side effect.
        inputs = tuple(request.candidates)
        candidates = tuple(
            SearchCandidate(config=item.config(), estimated_cost=item.estimated_cost)
            for item in inputs
        )
        scores_by_identity = {
            candidate.identity: item.scores
            for candidate, item in zip(candidates, inputs, strict=True)
        }

        def evaluate(stage: int, active: tuple[SearchCandidate, ...]) -> dict[str, float]:
            missing = [
                candidate.config.model
                for candidate in active
                if stage not in scores_by_identity[candidate.identity]
            ]
            if missing:
                raise ValueError(f"missing stage {stage} scores for {missing}")
            return {
                candidate.identity: scores_by_identity[candidate.identity][stage]
                for candidate in active
            }

        result = holder.require().search(
            incumbent_cost=request.incumbent_cost,
            candidates=candidates,
            evaluate=evaluate,
            minimum_savings=request.minimum_savings,
        )
        evaluated_first = len(result.rounds[0].evaluated) if result.rounds else 0
        return SearchConfigurationsOutput(
            survivor_models=tuple(candidate.config.model for candidate in result.survivors),
            round_sizes=tuple(len(round_.evaluated) for round_ in result.rounds),
            prefiltered_count=len(candidates) - evaluated_first,
        )

    def frontier_handler(request: GetFrontierInput) -> GetFrontierOutput:
        entries = holder.require().get_frontier(
            tenant_id=_tenant(request.tenant_id), call_site_id=request.call_site_id
        )
        return GetFrontierOutput(entries=entries, entry_count=len(entries))

    def authorize_handler(request: AuthorizeDeploymentInput) -> AuthorizeDeploymentOutput:
        tenant = _tenant(request.tenant_id)
        deployment = holder.require().authorize_deployment(
            tenant_id=tenant,
            deployment_id=request.deployment_id,
            policy=ApplicationPolicy(
                tenant_id=tenant,
                call_site_id=request.call_site_id,
                mode=request.mode,
                enabled=request.policy_enabled,
            ),
            source_config_identity=request.source_config_identity,
            target_config=OptimizationConfig(
                model=request.target_model,
                provider=request.target_provider,
                reasoning_effort=request.reasoning_effort,
                max_tokens=request.max_tokens,
                cache_breakpoint=request.cache_breakpoint,
                history_depth=request.history_depth,
            ),
            authorized_by=request.authorized_by,
            authorized_at=request.authorized_at,
        )
        return AuthorizeDeploymentOutput(
            deployment_id=deployment.id,
            authorized=True,
            kill_switch_active=deployment.kill_switch_active,
        )

    def active_handler(request: GetActiveDeploymentInput) -> GetActiveDeploymentOutput:
        deployment = holder.require().get_active_deployment(
            tenant_id=_tenant(request.tenant_id), call_site_id=request.call_site_id
        )
        if deployment is None:
            return GetActiveDeploymentOutput(found=False)
        return GetActiveDeploymentOutput(
            found=True,
            deployment_id=deployment.id,
            target_model=deployment.target_config.model,
            kill_switch_active=deployment.kill_switch_active,
            ramp_percentage=deployment.ramp_percentage,
            gateway_policy_json=_gateway_policy_json(deployment),
        )

    def stop_handler(request: StopDeploymentInput) -> StopDeploymentOutput:
        stopped = holder.require().stop_deployments(
            tenant_id=_tenant(request.tenant_id),
            call_site_id=request.call_site_id,
            stopped_by=request.stopped_by,
            reason=request.reason,
        )
        return StopDeploymentOutput(
            stopped_deployment_ids=tuple(row.id for row in stopped), on_baseline=True
        )

    def list_deployments_handler(request: ListDeploymentsInput) -> ListDeploymentsOutput:
        service = holder.require()
        tenant = _tenant(request.tenant_id)
        rows = service.list_deployments(tenant_id=tenant, call_site_id=request.call_site_id)
        active = service.get_active_deployment(tenant_id=tenant, call_site_id=request.call_site_id)
        active_id = active.id if active is not None else None
        return ListDeploymentsOutput(
            entries=tuple(
                DeploymentHistoryEntry(
                    deployment_id=row.id,
                    target_model=row.target_config.model,
                    target_provider=row.target_config.provider,
                    ramp_percentage=row.ramp_percentage,
                    authorized_by=row.authorized_by,
                    authorized_at=row.authorized_at,
                    stopped=row.kill_switch_active,
                    stopped_by=row.stopped_by,
                    stopped_at=row.stopped_at,
                    stop_reason=row.stop_reason,
                    active=row.id == active_id,
                )
                for row in rows
            ),
            on_baseline=active_id is None,
        )

    def configure_continuous_handler(
        request: ConfigureContinuousOptimizationInput,
    ) -> ConfigureContinuousOptimizationOutput:
        tenant = _tenant(request.tenant_id)
        service = holder.require()
        policy = OptimizationControlPolicy(
            tenant_id=tenant,
            id=f"continuous:{request.call_site_id}",
            call_site_id=request.call_site_id,
            incumbent_model=request.incumbent_model,
            enabled=request.enabled,
            mode=request.mode,
            provider_key_refs=tuple(
                ProviderKeyRef(provider=provider, secret_ref=secret_ref)
                for provider, secret_ref in expand_secret_refs(
                    tenant,
                    ((item.provider, item.secret_ref) for item in request.provider_key_refs),
                )
            ),
            minimum_new_calls=request.minimum_new_calls,
            cooldown_hours=request.cooldown_hours,
            max_latency_factor=request.max_latency_factor,
            max_candidates=request.max_candidates,
            performance_regression_factor=request.performance_regression_factor,
            criterion=request.criterion,
            customer_evals_enabled=request.customer_evals_enabled,
            updated_at=service.control_time(),
        )
        stored = service.save_control_policy(tenant_id=tenant, policy=policy)
        return ConfigureContinuousOptimizationOutput(policy=stored)

    def run_continuous_handler(
        request: RunContinuousOptimizationInput,
    ) -> RunContinuousOptimizationOutput:
        cycle = holder.require().tick(
            tenant_id=_tenant(request.tenant_id),
            call_site_id=request.call_site_id,
            force=request.force,
        )
        return RunContinuousOptimizationOutput(cycle=cycle)

    def continuous_status_handler(
        request: GetContinuousOptimizationStatusInput,
    ) -> GetContinuousOptimizationStatusOutput:
        tenant = _tenant(request.tenant_id)
        policy = holder.require().get_control_policy(
            tenant_id=tenant, call_site_id=request.call_site_id
        )
        cycles = holder.require().list_control_cycles(
            tenant_id=tenant, call_site_id=request.call_site_id
        )
        return GetContinuousOptimizationStatusOutput(
            configured=policy is not None,
            policy=policy,
            latest_cycle=cycles[-1] if cycles else None,
            cycles=cycles,
        )

    registry.register(
        capability(
            name="lint_call_site",
            input_model=LintCallSiteInput,
            output_model=LintCallSiteOutput,
            handler=lint_handler,
            description=(
                "Report structural cache misalignment and exact duplicate calls within a run; "
                "never rewrites prompt semantics."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                LintCallSiteInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                    calls=(),
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="authorize_optimization_deployment",
            input_model=AuthorizeDeploymentInput,
            output_model=AuthorizeDeploymentOutput,
            handler=authorize_handler,
            description=(
                "Authorize a production deployment only from an explicit enabled "
                "per-call-site application policy."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                AuthorizeDeploymentInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    deployment_id="deploy-1",
                    call_site_id="support.reply",
                    mode=ApplicationMode.APPROVE,
                    policy_enabled=True,
                    source_config_identity="a" * 64,
                    target_model="claude-haiku-4-5",
                    target_provider="anthropic",
                    authorized_by="user-1",
                    authorized_at=datetime(2026, 8, 22),
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="get_active_optimization_deployment",
            input_model=GetActiveDeploymentInput,
            output_model=GetActiveDeploymentOutput,
            handler=active_handler,
            description="Return the separately authorized active deployment for one call site.",
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                GetActiveDeploymentInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="stop_optimization_deployment",
            input_model=StopDeploymentInput,
            output_model=StopDeploymentOutput,
            handler=stop_handler,
            description=(
                "Stop every live deployment at a call site so enforcement returns to the "
                "host's original configuration, recording who stopped it and why."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                StopDeploymentInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                    stopped_by="user-1",
                    reason="conversion dropped after rollout",
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="list_optimization_deployments",
            input_model=ListDeploymentsInput,
            output_model=ListDeploymentsOutput,
            handler=list_deployments_handler,
            description=(
                "List a call site's deployment history, newest first, so an operator can "
                "see what is live, what preceded it, and why anything was stopped."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                ListDeploymentsInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="search_configurations",
            input_model=SearchConfigurationsInput,
            output_model=SearchConfigurationsOutput,
            handler=search_handler,
            description=(
                "Cost-prefilter discrete request configurations, then evaluate all survivors "
                "at 50, 200, and 1000 observed examples while retaining the top half."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                SearchConfigurationsInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                    incumbent_cost=Decimal("0.10"),
                    candidates=(),
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="get_optimization_frontier",
            input_model=GetFrontierInput,
            output_model=GetFrontierOutput,
            handler=frontier_handler,
            description=(
                "Return every retained cost/constraint frontier row for one tenant call site, "
                "including replay-only and failed candidates."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                GetFrontierInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="configure_continuous_optimization",
            input_model=ConfigureContinuousOptimizationInput,
            output_model=ConfigureContinuousOptimizationOutput,
            handler=configure_continuous_handler,
            description=(
                "Configure one stable call site for evidence-triggered model experiments, "
                "including the quality objective, spend cadence, and latency constraint."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                ConfigureContinuousOptimizationInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                    incumbent_model="deepseek-v4-pro",
                    provider_key_refs=(
                        ProviderSecretRefInput(provider="deepseek", secret_ref="DEEPSEEK_API_KEY"),
                    ),
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="run_continuous_optimization",
            input_model=RunContinuousOptimizationInput,
            output_model=RunContinuousOptimizationOutput,
            handler=run_continuous_handler,
            description=(
                "Check new evidence and automatically run the bounded multi-model eval only "
                "when policy triggers warrant it; retain the full decision and experiment cost."
            ),
            surfaces=_SURFACES,
            mode=Mode.ASYNC_JOB,
            examples=(
                RunContinuousOptimizationInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                ),
            ),
        )
    )
    registry.register(
        capability(
            name="get_continuous_optimization_status",
            input_model=GetContinuousOptimizationStatusInput,
            output_model=GetContinuousOptimizationStatusOutput,
            handler=continuous_status_handler,
            description=(
                "Return the policy and retained run history, including triggers, no-ops, "
                "quality, cost, median/tail latency, experiment spend, and final decisions."
            ),
            surfaces=_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(
                GetContinuousOptimizationStatusInput(
                    tenant_id="00000000-0000-0000-0000-000000000000",
                    call_site_id="support.reply",
                ),
            ),
        )
    )


def bind_runtime(registry: Registry, service: OptimizationService) -> None:
    holder = _HOLDERS.get(registry)
    if holder is None:
        raise OptimizationNotWiredError("call register(registry) before bind_runtime()")
    holder.service = service


def _tenant(value: str) -> TenantId:
    from uuid import UUID

    return TenantId(UUID(value))


def _gateway_policy_json(deployment: OptimizationDeployment) -> str:
    """Render the strict snapshot consumed by the fail-open gateway."""
    patch: dict[str, object] = {"model": deployment.target_config.model}
    if deployment.target_config.reasoning_effort is not None:
        patch["reasoningEffort"] = deployment.target_config.reasoning_effort
    if deployment.target_config.max_tokens is not None:
        patch["maxTokens"] = deployment.target_config.max_tokens
    return json.dumps(
        {
            "id": deployment.id,
            "provider": deployment.target_config.provider,
            "callSiteId": deployment.policy.call_site_id,
            "sourceConfigId": deployment.source_config_identity,
            "rolloutPercent": deployment.ramp_percentage,
            "patch": patch,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


__all__ = [
    "AuthorizeDeploymentInput",
    "AuthorizeDeploymentOutput",
    "ConfigureContinuousOptimizationInput",
    "ConfigureContinuousOptimizationOutput",
    "DeploymentHistoryEntry",
    "GetActiveDeploymentInput",
    "GetActiveDeploymentOutput",
    "GetContinuousOptimizationStatusInput",
    "GetContinuousOptimizationStatusOutput",
    "GetFrontierInput",
    "GetFrontierOutput",
    "LintCallSiteInput",
    "LintCallSiteOutput",
    "ListDeploymentsInput",
    "ListDeploymentsOutput",
    "OptimizationNotWiredError",
    "PromptBlockInput",
    "ProviderSecretRefInput",
    "RunContinuousOptimizationInput",
    "RunContinuousOptimizationOutput",
    "SearchCandidateInput",
    "SearchConfigurationsInput",
    "SearchConfigurationsOutput",
    "StopDeploymentInput",
    "StopDeploymentOutput",
    "TrafficCallInput",
    "bind_runtime",
    "register",
]
