"""The FastAPI app — a thin projection of the capability registry (§3/§4).

``build_app`` builds a FastAPI app whose routes are PROJECTED from the registry: one
route per ``Surface.API`` capability, shaped by its mode (request_response /
async_job / webhook_inbound / streaming). No capability is hand-written into the
app; nothing without the API surface is reachable. The tenant is resolved from the
API key on every route and overrides the body, so a caller can only ever act on its
own tenant. Rollup responses carry both H7 fields (the capability output models
already serialize ``minimum_tier`` + ``confidence_distribution``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI
from valuemaxx.api.dashboard import mount_dashboard
from valuemaxx.api.jobs import JobStore
from valuemaxx.api.mcp_route import mount_mcp_route
from valuemaxx.api.principal import PrincipalResolver
from valuemaxx.api.projection import (
    mount_capabilities,
    mount_eval_result_route,
    mount_eval_run_route,
    mount_github_install_route,
    mount_github_setup_route,
)

if TYPE_CHECKING:
    from starlette.types import Lifespan
    from valuemaxx.auth.port import IngestKeyDirectory, SessionVerifier
    from valuemaxx.capabilities import Registry
    from valuemaxx.eval.capabilities import EvalResultReporter, EvalRunStarter


class _NoSessions:
    """Refuses every session. The default when no identity provider is configured.

    Self-hosted and test deployments run key-only; making the verifier optional
    rather than required keeps those paths working untouched.
    """

    async def verify(self, token: str) -> None:
        return None


async def _healthz() -> dict[str, str]:
    """Is this process up. Deliberately touches nothing else — not the database,
    not the identity provider. A liveness check that fails on a dependency outage
    turns someone else's problem into an outage of our own."""
    return {"status": "ok"}


def build_app(
    registry: Registry,
    *,
    api_keys: dict[str, str],
    webhook_secret: bytes,
    lifespan: Lifespan[FastAPI] | None = None,
    session_verifier: SessionVerifier | None = None,
    directory: IngestKeyDirectory | None = None,
    dashboard: bool = True,
    eval_run_starter: EvalRunStarter | None = None,
    eval_result_reporter: EvalResultReporter | None = None,
    github_webhook_secret: bytes | None = None,
    github_console_path: str = "/",
) -> FastAPI:
    """Build the API app: project every ``Surface.API`` capability onto a route.

    Args:
        registry: the capability registry to project (e.g. the canonical one from
            ``valuemaxx.agent_integrability.discovery.build_default_registry``).
        api_keys: the ingest/API key -> tenant map used to resolve the tenant.
        webhook_secret: the HMAC secret for verifying ``webhook_inbound`` bodies.
        session_verifier: resolves a console session cookie to a principal. When
            ``None`` the app is key-only, which is what a self-hosted deployment
            without an identity provider wants.
        dashboard: whether to serve the local dashboard at ``GET /``. Turn it OFF
            when a console SPA is served from the same origin: the dashboard claims
            ``/`` outright, and the console is a 404 fallback, so leaving both on
            means a signed-in user lands on the self-hosted dashboard — a different
            product, reading a different credential — and never sees the console.
        directory: resolves an ingest key MINTED in the console, after the
            configured ``api_keys`` map has missed. ``None`` means configured keys
            are the only kind, which is again the self-hosted case.
        eval_run_starter: verifies a customer CI's GitHub OIDC token and returns the
            job it may run. Stored on ``app.state`` and read per request, because a
            server building it from the store bridge only has one after startup.
            Absent, ``POST /start_eval_run`` 404s — honest about a feature that is off.
        eval_result_reporter: accepts a run reported by a customer's CI, authenticated
            by its job token. Same lifecycle as ``eval_run_starter``.
        github_webhook_secret: the GitHub App's webhook secret. ``None`` leaves the
            installation webhook unmounted — verifying nothing would make it an
            unauthenticated write of which repositories a tenant has.
        lifespan: an optional ASGI lifespan context manager run on startup/shutdown
            (the assembly app uses it to open its store + wire persistence runtimes,
            and dispose the engine on shutdown). When ``None`` there is no
            startup/shutdown behavior — the pure projection.
    """
    app = FastAPI(
        title="valuemaxx",
        description="AI margin intelligence — cost-per-outcome with confidence.",
        lifespan=lifespan,
    )
    auth = PrincipalResolver(
        api_keys=api_keys,
        session_verifier=session_verifier if session_verifier is not None else _NoSessions(),
        directory=directory,
    )
    jobs = JobStore()
    # Liveness, before anything else claims a path. A platform health check is a
    # GET with no credential; every capability route is POST-only, so pointing a
    # check at one 405s forever and the machine is held out of rotation while
    # serving perfectly well.
    app.add_api_route("/healthz", _healthz, methods=["GET"], include_in_schema=False)
    mount_capabilities(
        app,
        registry,
        auth=auth,
        jobs=jobs,
        webhook_secret=webhook_secret,
    )
    # The MCP transport: POST /mcp speaks JSON-RPC over the same registry + auth, so
    # `valuemaxx up` serves an MCP URL alongside the API routes.
    app.state.eval_run_starter = eval_run_starter
    app.state.eval_result_reporter = eval_result_reporter
    mount_eval_run_route(app)
    mount_eval_result_route(app)
    mount_github_install_route(app, github_webhook_secret)
    mount_github_setup_route(app, auth, github_console_path)
    mount_mcp_route(app, registry, auth)
    # The local dashboard at GET / — `valuemaxx view`'s destination. Mounted last so a
    # capability named `/` could never be shadowed by it, and skipped entirely when a
    # console is served from this origin (see `dashboard`).
    if dashboard:
        mount_dashboard(app)
    return app


__all__ = ["build_app"]
