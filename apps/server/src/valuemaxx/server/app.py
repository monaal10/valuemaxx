"""The runnable backend assembly — boot the store, wire capabilities, serve routes.

:func:`create_app` is the single composition root that turns the engine + the API
projection into a running server:

1. build the canonical capability registry via
   :func:`~valuemaxx.agent_integrability.discovery.build_default_registry`;
2. project it onto FastAPI routes via the existing
   :func:`~valuemaxx.api.app.build_app` (one route per ``Surface.API`` capability,
   tenant resolved from the API key);
3. on ASGI **startup** (a FastAPI lifespan), open the
   :class:`~valuemaxx.server.store_bridge.StoreBridge` over the configured
   ``database_url`` — this runs ``upgrade_to_head`` migrations and builds the async
   store behind synchronous repositories — then inject those repositories into the
   capability runtimes that need persistence: capture's OTLP-in (so a span lands in
   the store as a CostEvent) and the metrics executor (so ``run_metric`` reads what
   was ingested — cost rollups by model/provider/agent and cost-per-outcome, the
   agent dimension resolved through the run repo's ``run_id -> Run.agent_name`` join);
4. on ASGI **shutdown**, close the bridge so the engine is disposed on its own loop.

Deferring the store to startup keeps importing this module side-effect-free, so the
module-level :data:`app` (the ASGI entrypoint ``uvicorn valuemaxx.server.app:app``
serves) builds no database at import time.
"""

from __future__ import annotations

import hashlib
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from anyio import create_task_group, sleep
from anyio.to_thread import run_sync
from valuemaxx.agent_integrability.discovery import build_default_registry
from valuemaxx.api.app import build_app
from valuemaxx.api.auth_proxy import mount_auth_proxy
from valuemaxx.api.connection_inbound import mount_connection_inbound_route
from valuemaxx.api.console import mount_console
from valuemaxx.attribution import AttributionRuntime
from valuemaxx.attribution import bind_runtime as bind_attribution_runtime
from valuemaxx.auth.neon import NeonAuthSessionVerifier
from valuemaxx.auth.secrets import SecretBox
from valuemaxx.capture import IngestRuntime, bind_ingest_runtime, default_pricebook
from valuemaxx.capture.pricing import compute_cost_usd
from valuemaxx.core import LabelSource, PriceBook
from valuemaxx.core.enums import Provenance
from valuemaxx.domain.eval import ProviderKeyRef
from valuemaxx.core.ids import TenantId
from valuemaxx.eval import EvalService
from valuemaxx.eval import bind_runtime as bind_eval_runtime
from valuemaxx.eval.providers import (
    AnthropicEvalProvider,
    ProviderCandidateRunnerFactory,
    StructuralReconstructibilityValidator,
    UrllibHttpPost,
)
from valuemaxx.metrics import MetricExecutor, MetricRuntime, MetricWindow
from valuemaxx.metrics import bind_runtime as bind_metrics_runtime
from valuemaxx.optimization import OptimizationService
from valuemaxx.optimization import bind_runtime as bind_optimization_runtime
from valuemaxx.optimization.control import observe_cost_events
from valuemaxx.outcomes.capabilities import bind_connections
from valuemaxx.outcomes.connection_service import ConnectionService
from valuemaxx.outcomes.instrument import OutcomeEmitter
from valuemaxx.outcomes.providers import load_provider_rules
from valuemaxx.outcomes.signal import SystemSignalClassMapper
from valuemaxx.outcomes.webhook import bind_and_emit, verified_by
from valuemaxx.server.auth_bridge import make_session_fetcher, neon_auth_engine, utc_now
from valuemaxx.server.auth_sender import httpx_auth_sender
from valuemaxx.server.credentials import CredentialRuntime, register_credential_capabilities
from valuemaxx.server.eval_gate import HttpPolicyPublisher, SandboxEvalGate
from valuemaxx.server.eval_runs import EvalRunStarter, TokenEvalResultReporter
from valuemaxx.server.provider_keys import StoredKeyResolver, stored_key_ref
from valuemaxx.server.settings import DEV_TENANT_ID, ServerSettings
from valuemaxx.server.sprites import SpritesClient, UrllibSpritesHttp
from valuemaxx.server.store_bridge import StoreBridge, SyncConnectionStore

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Mapping

    from fastapi import FastAPI
    from valuemaxx.capabilities import Registry
    from valuemaxx.domain import EvalRecommendation
    from valuemaxx.domain.connection import ConnectionRecord
    from valuemaxx.domain.optimization import OptimizationControlPolicy, OptimizationObservation


class _UuidGen:
    """The injected production id source — outcome ids are random, never sequential."""

    def new(self) -> str:
        """Return a fresh outcome id."""
        return str(uuid4())


class _SystemClock:
    """The injected production clock — tz-aware UTC now (no bare datetime.now in app code)."""

    def now(self) -> datetime:
        """Return the current tz-aware UTC time."""
        return datetime.now(UTC)


# The default metrics aggregation window — effectively all of recorded time. The
# ``run_metric`` query reads every cost event in the tenant scope; a caller scopes
# tighter via the metric filters. (Per-window querying is a future capability arg.)
_WINDOW_START = datetime(1970, 1, 1, tzinfo=UTC)
_WINDOW_END = datetime(9999, 12, 31, tzinfo=UTC)

# How far back a delayed outcome may reach to claim a run by shared entity id (T4).
# 24h covers the common "the deal closed the next morning" case without letting an
# outcome bind to a week-old run it had nothing to do with. Entity-matched bindings are
# labeled `candidate` regardless, so this bounds a fallback, never a billing-grade link.
_ENTITY_BINDING_WINDOW = timedelta(hours=24)

# The tenant `run_metric` falls back to when no request scope is set (CLI/MCP on a
# single-tenant self-host). Every HTTP request overrides it via `metric_tenant_scope`.
_FALLBACK_TENANT = TenantId(UUID(DEV_TENANT_ID))
_LOG = logging.getLogger(__name__)


def _session_verifier(settings: ServerSettings) -> NeonAuthSessionVerifier | None:
    """Build the console session verifier, or ``None`` for a key-only deployment.

    ``None`` is the right answer for a self-hosted backend with no identity
    provider: it authenticates with ingest keys alone and has no console sessions to
    verify. Returning a verifier that refuses everything would be the same thing
    with more moving parts.
    """
    if not settings.neon_auth_base_url:
        return None
    engine = neon_auth_engine(settings.database_url)
    return NeonAuthSessionVerifier(
        fetch_session=make_session_fetcher(engine),
        now=utc_now,
    )


def _wire_runtimes(
    registry: Registry,
    bridge: StoreBridge,
    settings: ServerSettings,
    resolve_key: Callable[[ProviderKeyRef], str] | None = None,
) -> OptimizationService:
    """Inject the store repositories into the capture + metrics capability runtimes."""
    clock = _SystemClock()
    pricebook = default_pricebook()
    # Price ingested spans with the curated starter book so a new user sees real dollar
    # numbers out of the box. The book is a list-price SNAPSHOT, so its computed costs are
    # ESTIMATED — never laundered to measured (the H7 axis). A span that declares its own
    # ai_margin.provenance (e.g. valuemaxx's SDK, or a gateway-reconciled cost) overrides.
    bind_ingest_runtime(
        registry,
        IngestRuntime(
            repo=bridge.cost_events,
            pricebook=pricebook,
            clock=clock,
            default_provenance=Provenance.ESTIMATED,
            # Register the run as its first span arrives. The attribution cascade
            # revalidates every deterministic run id against this repo and refuses one
            # it cannot find, so without this an outcome can never bind exactly and
            # cost-per-outcome stays null.
            run_repo=bridge.runs,
            # Keep the prompt + response text of a captured call so the eval funnel can
            # REPLAY it against a candidate. Only populated when the host opted into
            # content capture — presence of the text is the consent signal.
            raw_record_repo=bridge.raw_records,
        ),
    )
    # Attribution: the binding cascade that turns an inbound outcome into a
    # tier-labeled link to the run that produced it. Without this the `bind_outcome`
    # and `list_review_queue` capabilities raise AttributionNotWiredError, so an
    # outcome can never be recorded and cost-per-outcome is permanently null — the
    # product's headline metric, unreachable.
    #
    # `judge` and `semantic_window` stay None: those power the LOWEST-confidence
    # (`likely`) tier, an LLM-judged semantic match. Leaving them unset means the
    # cascade stops at the entity/time fallback rather than guessing, which is the
    # honest default — a binding we cannot make deterministically should surface for
    # human review, not be invented by a model the operator never configured.
    bind_attribution_runtime(
        registry,
        AttributionRuntime(
            run_repo=bridge.runs,
            review_queue=bridge.review_queue,
            entity_window=_ENTITY_BINDING_WINDOW,
            # Persist the bound outcome, or metrics never see it: the executor reads
            # outcomes from the store, so an unpersisted outcome leaves
            # verified_outcome_count at zero and cost-per-outcome null.
            outcome_repo=bridge.outcome_events,
        ),
    )

    # Eval: the "would a cheaper model hold this outcome" funnel. Its three seams
    # (judge, provider tokenizer, reconstructibility validator) had only test stubs, so
    # `run_eval_funnel` raised EvalNotWiredError and the model-recommendation surface
    # was permanently empty. The judge/tokenizer share one Anthropic-backed provider;
    # the CANDIDATE's key rides each request (`candidate_secret_ref`) so a user
    # evaluates with their own key and it is never persisted with the recommendation.
    eval_http = UrllibHttpPost()
    policy_publisher = (
        HttpPolicyPublisher(
            gateway_url=settings.gateway_url, control_key=settings.gateway_control_key
        )
        if settings.gateway_control_key
        else None
    )

    def check_key(tenant_id: TenantId, provider: str) -> str | None:
        """The tenant's own key for one provider, or None if they have not saved one.

        None rather than an exception: a missing key is a normal state for someone who
        has not finished setting up, and the check says so plainly instead of failing
        as though something broke.
        """
        if resolve_key is None:
            return None
        try:
            return resolve_key(
                ProviderKeyRef(provider=provider, secret_ref=stored_key_ref(tenant_id, provider))
            )
        except (KeyError, ValueError):
            return None

    # One client serves as both loader and sandbox executor — it is the same API and
    # the same sprite, and splitting it would mean two tokens for one thing.
    sprites = (
        SpritesClient(
            http=UrllibSpritesHttp(token=settings.sprites_token, base_url=settings.sprites_base_url)
        )
        if settings.sprites_token
        else None
    )
    eval_provider = AnthropicEvalProvider(http=eval_http, api_key=settings.eval_judge_api_key or "")
    eval_service = EvalService(
        dataset_repo=bridge.eval_datasets,
        recommendation_repo=bridge.eval_recommendations,
        # Where `confirm_eval_suite` writes. Without it the capability refuses rather
        # than accepting a confirmation it would drop.
        repo_binding_repo=bridge.eval_bindings,
        validator=StructuralReconstructibilityValidator(),
        judge=eval_provider,
        provider=eval_provider,
        # Grade the tenant's REAL recorded outcomes. Without this the funnel falls
        # back to its built-in sample, and a recommendation from fabricated cases
        # says nothing about the host's workload while sounding just as confident.
        outcome_repo=bridge.outcome_events,
        # The replay corpus: without it the funnel can only compare stored strings
        # instead of re-running real prompts against the candidate.
        raw_record_repo=bridge.raw_records,
        # "Switch and save X%" needs both halves: the tenant's observed traffic and
        # a pricebook to reprice it against. `compute_cost_usd` is INJECTED because
        # eval and capture are contractually independent packages.
        cost_repo=bridge.cost_events,
        pricebook=pricebook,
        price=compute_cost_usd,
        candidate_runner_factory=ProviderCandidateRunnerFactory(http=eval_http),
        # The hosted-sandbox executor. Both are None without a Sprites token, and that
        # is a working state rather than a broken one: an upload then refuses outright
        # instead of accepting a suite it has nowhere to put, and nothing silently
        # reports a suite as ready when it was never run.
        bundle_loader=sprites,
        sandbox_client=sprites,
        gateway_url=settings.gateway_url,
        # `eval build --check` publishes its own one-armed policy so the gateway
        # attaches the customer's key. Without this the check runs uncredentialed and
        # can only ever report an authentication failure, which reads as "your suite is
        # broken" for a suite that is fine.
        check_policies=policy_publisher,
        resolve_provider_key=check_key,
        # Without this an upload loads a suite that nothing can find afterwards.
        artifact_repo=bridge.eval_artifacts,
    )
    bind_eval_runtime(
        registry,
        eval_service,
    )

    catalog_revision, price_revision = _pricebook_revisions(pricebook)

    def observe(
        tenant_id: TenantId, policy: OptimizationControlPolicy, observed_at: datetime
    ) -> OptimizationObservation:
        return observe_cost_events(
            bridge.cost_events.list_in_window(tenant_id, _WINDOW_START, _WINDOW_END),
            policy=policy,
            observed_at=observed_at,
        )

    def run_automatic(policy: OptimizationControlPolicy) -> EvalRecommendation | None:
        return eval_service.run_automatic_eval_funnel(
            tenant_id=policy.tenant_id,
            incumbent_model=policy.incumbent_model,
            provider_secret_refs=policy.provider_secret_refs,
            label_source=LabelSource.OUTCOME_LABEL,
            call_site_id=policy.call_site_id,
            criterion=policy.criterion,
            max_latency_factor=policy.max_latency_factor,
            max_candidates=policy.max_candidates,
        )

    optimization_service = OptimizationService(
        findings=bridge.optimization_findings,
        frontiers=bridge.optimization_frontier,
        deployments=bridge.optimization_deployments,
        policies=bridge.optimization_policies,
        cycles=bridge.optimization_cycles,
        observe=observe,
        run_automatic=run_automatic,
        catalog_revision=catalog_revision,
        price_revision=price_revision,
        clock=clock.now,
        cycle_id=lambda: str(uuid4()),
        # The SECOND gate. None without a sandbox executor, which is a working state:
        # the loop then runs prod replay alone rather than withholding every
        # recommendation for a suite it has no way to run.
        run_customer_eval=(
            SandboxEvalGate(
                artifacts=bridge.eval_artifacts,
                sandbox=sprites,
                policies=policy_publisher,
                gateway_url=settings.gateway_url,
                result_url=settings.eval_result_url,
                job_secret=settings.eval_job_token_secret,
                margin=Decimal(settings.eval_gate_margin),
                resolve_key=resolve_key,
            )
            if sprites is not None and settings.eval_job_token_secret
            else None
        ),
    )
    bind_optimization_runtime(
        registry,
        optimization_service,
    )

    executor = MetricExecutor(
        cost_repo=bridge.cost_events,
        outcome_repo=bridge.outcome_events,
        run_repo=bridge.runs,
    )
    bind_metrics_runtime(
        registry,
        MetricRuntime(
            # A fallback only. The HTTP surface sets `metric_tenant_scope` from the
            # resolved API key on every request, so this value is used only when a
            # caller reaches the capability out-of-band (CLI/MCP in single-tenant
            # self-host). Binding one tenant here and serving it to everyone was a
            # cross-tenant leak, not merely a wrong number.
            tenant_id=_FALLBACK_TENANT,
            executor=executor,
            window=MetricWindow(start=_WINDOW_START, end=_WINDOW_END),
            # Takes the tenant so the DENOMINATOR follows the request scope too — a
            # zero-arg provider would close over one tenant and leak the other half.
            outcomes=lambda tenant: bridge.outcome_events.list_in_window(
                tenant, _WINDOW_START, _WINDOW_END
            ),
        ),
    )
    return optimization_service


async def _continuous_optimization_loop(
    service: OptimizationService,
    tenant_ids: tuple[TenantId, ...],
    interval_seconds: float,
) -> None:
    """Continuously check policies; the coordinator itself decides whether to spend."""
    while True:
        # Do not stampede paid provider calls on every process restart. A configured
        # policy gets an explicit first run from onboarding; scheduled maintenance
        # begins after the normal check interval.
        await sleep(interval_seconds)
        for tenant_id in tenant_ids:
            try:
                policies = await run_sync(
                    partial(service.list_control_policies, tenant_id=tenant_id)
                )
                for policy in policies:
                    if policy.enabled:
                        await run_sync(
                            partial(
                                service.tick,
                                tenant_id=tenant_id,
                                call_site_id=policy.call_site_id,
                            )
                        )
            except Exception:  # the next tenant/check must survive one broken policy/store
                _LOG.exception("continuous optimization check failed for tenant %s", tenant_id)


def _pricebook_revisions(pricebook: PriceBook) -> tuple[str, str]:
    """Fingerprint model availability separately from rates so triggers stay explainable."""
    catalog = sorted(
        (card.provider, card.model, card.effective_from.isoformat()) for card in pricebook.cards
    )
    prices = sorted(
        json.dumps(card.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        for card in pricebook.cards
    )
    return (_fingerprint(catalog), _fingerprint(prices))


def _fingerprint(value: object) -> str:
    material = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(material.encode()).hexdigest()


def create_app(settings: ServerSettings | None = None) -> FastAPI:
    """Build the runnable FastAPI app: routes now; store + migrations + wiring at startup.

    Builds and projects the capability registry immediately so the routes exist, and
    registers a lifespan that opens the store bridge (running migrations), wires the
    persistence runtimes, and disposes the engine on shutdown. Pass an explicit
    ``settings`` (tests do); otherwise read the environment via
    :class:`~valuemaxx.server.settings.ServerSettings`.
    """
    resolved = settings if settings is not None else ServerSettings()
    registry = build_default_registry()

    # Credential capabilities are registered here rather than discovered, because
    # they need storage injected. The storage itself arrives at startup — importing
    # this module must not open a database — so they are bound to a holder the
    # lifespan fills in, the same shape the capture and metrics runtimes use.
    credentials = CredentialRuntime()
    register_credential_capabilities(
        registry,
        credentials,
        gateway_url=resolved.gateway_url,
        secrets_key=resolved.secrets_key,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        bridge = StoreBridge.open(resolved.database_url, run_migrations=resolved.run_migrations)
        app.state.store_bridge = bridge
        app.state.aliases = bridge.aliases
        credentials.bind(bridge)
        if resolved.secrets_key:
            # Exposed on app.state so the optimization loop can resolve a tenant's
            # own provider key for a candidate run. Without this, a hosted customer
            # could save a key that nothing would ever read.
            app.state.provider_key_resolver = StoredKeyResolver(
                box=SecretBox(resolved.secrets_key),
                active_for=credentials.active_provider_key,
            )
        # The eval gate resolves the same sealed key, so the gateway can attach it to
        # arms on the customer's behalf and the sandbox holds no credential at all.
        key_resolver = getattr(app.state, "provider_key_resolver", None)
        optimization_service = _wire_runtimes(
            registry,
            bridge,
            resolved,
            resolve_key=key_resolver.resolve if key_resolver is not None else None,
        )

        # The two endpoints a customer's CI talks to. Both stay UNMOUNTED unless the
        # deployment has configured a token secret and somewhere to report to: without
        # either, a runner is handed a token derived from a guessable value, or runs a
        # comparison nobody will ever see. A 404 says the feature is off; a
        # half-configured one that answers is worse than one that does not.
        #
        # The gateway address is `gateway_url` — the SAME one a customer's SDK is told
        # to use. A second setting for it could drift, and eval traffic would then be
        # measured somewhere the workload does not run.
        app.state.eval_run_starter = (
            EvalRunStarter(
                bindings=bridge.eval_bindings,
                jobs=bridge.eval_jobs,
                secret=resolved.eval_job_token_secret,
                gateway_url=resolved.gateway_url,
                result_url=resolved.eval_result_url,
            )
            if resolved.eval_job_token_secret and resolved.eval_result_url
            else None
        )
        # The false-parity guard's evidence: what the GATEWAY served per arm, which is
        # the only source a runner cannot fake. With it wired, a reported run comes back
        # `arms_verified: true` and an arm that served nothing is refused.
        cost_events = bridge.cost_events

        def served_counts(tenant_id: TenantId, experiment_id: str) -> Mapping[str, int]:
            return cost_events.count_by_variant(tenant_id, experiment_id)

        # The false-parity guard's evidence: what the GATEWAY served per arm, which is
        # the only source a runner cannot fake. With it wired, a reported run comes back
        # `arms_verified: true` and an arm that served nothing is refused.
        app.state.eval_result_reporter = (
            TokenEvalResultReporter(jobs=bridge.eval_jobs, served_counts=served_counts)
            if resolved.eval_job_token_secret
            else None
        )

        # The emitter an inbound third-party delivery binds through. `outcome_events` is
        # already a Sync facade (it calls through the portal itself), so this is safe to
        # hold and call from a request handler — unlike the raw async repositories.
        app.state.outcome_emitter = OutcomeEmitter(
            repository=bridge.outcome_events,
            mapper=SystemSignalClassMapper(),
            clock=_SystemClock(),
            uuid_gen=_UuidGen(),
        )
        if resolved.secrets_key:
            box = SecretBox(resolved.secrets_key)
            bind_connections(
                registry,
                ConnectionService(
                    store=SyncConnectionStore(bridge.portal, bridge.connections),
                    seal=lambda plaintext: (
                        (sealed := box.seal(plaintext)).ciphertext,
                        sealed.nonce,
                    ),
                    # The URL a customer pastes into their provider must be reachable
                    # from the public internet, so it is the gateway origin rather than
                    # this app's internal address.
                    origin=resolved.gateway_url,
                    now=lambda: datetime.now(UTC),
                ),
            )
        tenant_ids = tuple(
            dict.fromkeys(
                TenantId(UUID(value)) for value in resolved.resolved_ingest_keys().values()
            )
        )
        try:
            async with create_task_group() as tasks:
                tasks.start_soon(
                    _continuous_optimization_loop,
                    optimization_service,
                    tenant_ids,
                    resolved.optimization_check_interval_seconds,
                )
                try:
                    yield
                finally:
                    tasks.cancel_scope.cancel()
        finally:
            bridge.close()

    app = build_app(
        registry,
        # resolved_ingest_keys() supplies a deterministic dev key when none is configured,
        # so `valuemaxx up` is usable zero-config (the same map auth + the metrics runtime
        # bind against). With real keys configured this is exactly those keys.
        api_keys=resolved.resolved_ingest_keys(),
        webhook_secret=resolved.webhook_secret_bytes(),
        lifespan=lifespan,
        # Keys minted in the console resolve through the store; configured keys still
        # resolve from the map above with no round trip.
        directory=credentials,
        session_verifier=_session_verifier(resolved),
        # With a console on this origin, the console IS the dashboard. Serving both
        # means `/` resolves to the self-hosted one and the console is unreachable.
        dashboard=not resolved.console_dist,
    )

    # The inbound webhook door for third-party connections. A fixed transport route,
    # like the OTLP collector, because the tenant comes from the URL token rather than
    # from an API key — a provider posting a webhook to us has no valuemaxx credential.
    #
    # The closures read app.state at REQUEST time: the store bridge is opened in the
    # lifespan, after routes are mounted, so binding the repository here directly would
    # capture nothing.
    # The store's engine lives on the blocking portal's event loop, not uvicorn's, so
    # awaiting a repository directly from a request handler raises "attached to a
    # different loop". `run_sync` hops to a worker thread and calls through the portal,
    # which is what keeps the blocking call off the request loop — the same shape the
    # ingest-key resolver uses on the same path.
    async def _resolve_connection(token_hash: str) -> ConnectionRecord | None:
        bridge: StoreBridge | None = getattr(app.state, "store_bridge", None)
        if bridge is None:
            return None
        return await run_sync(
            lambda: bridge.portal.call(bridge.connections.resolve_by_token_hash, token_hash)
        )

    async def _handle_delivery(
        *, connection: ConnectionRecord, body: bytes, at: datetime
    ) -> str | None:
        bridge: StoreBridge | None = getattr(app.state, "store_bridge", None)
        if bridge is not None:
            # Only the first one moves it; this is what turns "we minted a URL" into
            # "this connection is demonstrably wired".
            await run_sync(
                lambda: bridge.portal.call(
                    partial(
                        bridge.connections.mark_received,
                        connection.tenant_id,
                        connection.id,
                        at=at,
                    )
                )
            )

        # The route has already verified with the PROVIDER's scheme, which is not the
        # one `receive_webhook` applies, so binding goes through the seam rather than
        # re-verifying: `verified_by` is the hand-over, and `bind_and_emit` will not
        # accept anything else.
        emitter = getattr(app.state, "outcome_emitter", None)
        if emitter is None:
            return None
        verified = verified_by(connection.provider, body)
        extracted: str | None = None
        for rule in load_provider_rules(connection.provider):
            result = bind_and_emit(
                verified, rule=rule, emitter=emitter, tenant_id=connection.tenant_id
            )
            # A template declares several rules and a delivery matches at most one; the
            # rest acknowledge without emitting. Stop at the one that bound something so
            # a later rule cannot overwrite what it reported.
            if result.extracted_via is not None:
                extracted = result.extracted_via
                break
        return extracted

    def _open_secret(*, ciphertext: str, nonce: str) -> str:
        if not resolved.secrets_key:
            msg = "VALUEMAXX_SECRETS_KEY is not set; inbound connections cannot verify"
            raise RuntimeError(msg)
        return SecretBox(resolved.secrets_key).open_parts(ciphertext, nonce)

    mount_connection_inbound_route(
        app,
        resolve=_resolve_connection,
        open_secret=_open_secret,
        handle=_handle_delivery,
        now=lambda: datetime.now(UTC),
    )

    # The assembled registry is the composition root's affordance: it is the SAME
    # ``Registry`` the surfaces project from and the runtimes bind against, so an
    # operator/test can re-bind a capability runtime (e.g. re-point ``run_metric`` at
    # the store's outcomes) without rebuilding the app. Exposed alongside the store
    # bridge the lifespan already publishes.
    app.state.registry = registry

    # Sign-in and sign-up. Proxied through our own origin rather than called from
    # the browser directly, so the session cookie is FIRST-party: a cookie set by
    # Neon's origin on app.valuemaxx.dev is third-party, which Safari blocks
    # outright and every other browser blocks in strict mode. Without this, sign-in
    # appears to succeed and every subsequent request is anonymous.
    if resolved.neon_auth_base_url:
        mount_auth_proxy(
            app,
            upstream_base=resolved.neon_auth_base_url,
            send=httpx_auth_sender(),
        )

    # Mounted last on purpose: the SPA fallback must lose to every capability
    # route and to the auth proxy. A missing build is a no-op, so a backend run
    # without a compiled console still serves its API.
    if resolved.console_dist:
        mount_console(app, dist=Path(resolved.console_dist))
    return app


app = create_app()
"""The ASGI entrypoint ``uvicorn valuemaxx.server.app:app`` serves (store opens on startup)."""


__all__ = ["app", "create_app"]
