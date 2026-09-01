"""Project the capability registry onto FastAPI routes (thin projection, §3/§4/H5).

``mount_capabilities`` iterates the registry's ``Surface.API`` capabilities and
projects each onto a route BY MODE:

* ``request_response`` -> ``POST /{name}`` whose body is the capability input model
  and whose response is the output model;
* ``async_job`` -> ``POST /{name}`` that submits a background job and returns
  ``{job_id}`` (202), plus the shared ``GET /jobs/{job_id}`` poll;
* ``webhook_inbound`` -> ``POST /{name}`` that verifies the HMAC signature over the
  RAW body before parsing, then dispatches;
* ``streaming`` -> ``POST /{name}`` that streams the result as SSE.

Every route resolves the tenant from the API key (never the body) and OVERRIDES any
``tenant_id`` in the payload with the authenticated tenant, so a caller can only ever
act on its own tenant. Nothing without the API surface is projected.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol, cast
from uuid import UUID, uuid4

from fastapi import Cookie, Depends, Header, HTTPException, Request, Response
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, ValidationError
from valuemaxx.api.errors import AuthError, JobNotFoundError, WebhookSignatureError
from valuemaxx.api.principal import (
    SESSION_COOKIE,
    SESSION_COOKIE_INSECURE,
    PrincipalResolver,
    session_token_from_cookie,
)
from valuemaxx.api.webhooks import verify_signature
from valuemaxx.attribution.capabilities import attribution_request_scope
from valuemaxx.auth.github_oidc import GithubOidcInvalidError
from valuemaxx.capabilities import Mode, Surface
from valuemaxx.capture.capabilities import IngestNotWiredError, ingest_attribute_maps
from valuemaxx.capture.otlp.collector import otlp_json_to_attribute_maps
from valuemaxx.core.alias import EntityAlias
from valuemaxx.core.ids import TenantId
from valuemaxx.eval.dispatch_auth import EvalDispatchDeniedError
from valuemaxx.eval.github_setup import GithubInstallNotOwnedError
from valuemaxx.metrics.capabilities import metric_tenant_scope

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import AbstractContextManager

    from fastapi import FastAPI
    from valuemaxx.api.jobs import JobStore
    from valuemaxx.capabilities import AnyCapability, Registry
    from valuemaxx.eval.capabilities import EvalResultReporter, EvalRunStarter
    from valuemaxx.server.eval_runs import GithubInstallLinker, GithubSetupLinker

    NowFn = Callable[[], datetime]

    class EntityAliasWriter(Protocol):
        """The one method the alias route needs from the store.

        Narrower than the repository on purpose: the route records a claim and never
        reads the closure back, so depending on the full repo would overstate what
        this surface can do.
        """

        async def append(self, tenant_id: TenantId, alias: EntityAlias, now: datetime) -> None: ...


async def _resolve(
    auth: PrincipalResolver, api_key: str | None, session_token: str | None = None
) -> str:
    """Resolve the tenant from an ingest key or a console session, or 401."""
    try:
        return await auth.resolve_tenant(api_key=api_key, session_token=session_token)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def _as_dict(raw: object) -> dict[str, object]:
    """Coerce a parsed JSON value to a string-keyed dict (non-objects -> empty)."""
    if isinstance(raw, dict):
        return {str(key): value for key, value in cast("dict[object, object]", raw).items()}
    return {}


async def _request_payload(request: Request) -> dict[str, object]:
    """Read and coerce the request JSON body to a string-keyed dict."""
    return _as_dict(await request.json())


def _scope(payload: dict[str, object], tenant_id: str, cap: AnyCapability) -> dict[str, object]:
    """Override ``tenant_id`` with the authenticated tenant iff the model has the field."""
    scoped = dict(payload)
    if "tenant_id" in cap.input_model.model_fields:
        scoped["tenant_id"] = tenant_id
    return scoped


def _validate(cap: AnyCapability, payload: dict[str, object]) -> BaseModel:
    # Validate with JSON-mode semantics, not dict-mode ``model_validate``: a strict
    # capability input (StrictModel, e.g. MetricDefinition) rejects a Python ``list``
    # for a ``tuple`` field in dict mode but accepts a JSON array in JSON mode. The
    # wire payload IS JSON, so re-serializing the (tenant-scoped) dict and validating
    # via ``model_validate_json`` makes the route accept exactly what JSON can express.
    try:
        return cap.input_model.model_validate_json(json.dumps(payload))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc


def _parse_raw(raw_body: bytes) -> dict[str, object]:
    try:
        parsed: object = json.loads(raw_body or b"{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail="malformed JSON body") from exc
    return _as_dict(parsed)


def _tenant_scope(tenant_id: str) -> AbstractContextManager[None] | None:
    """The per-request metric tenant scope, or None if the tenant is not a UUID.

    Capabilities whose input model has no `tenant_id` field (`MetricDefinition` —
    the tenant is deliberately never trusted from the body) receive the resolved
    tenant out-of-band through this scope. Without it the metrics runtime fell back
    to one tenant chosen at startup and served it to every caller.

    A non-UUID tenant (a self-host key map may use any string) simply gets no scope
    rather than a 500: the runtime's own fallback still applies, and a malformed
    tenant must never take down capabilities that do not consult the scope at all.
    """
    try:
        return metric_tenant_scope(TenantId(UUID(tenant_id)))
    except ValueError:
        return None


def read_session_token(
    secure: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    plain: str | None = Cookie(default=None, alias=SESSION_COOKIE_INSECURE),
) -> str | None:
    """The console's session token, whichever spelling the cookie arrived under.

    Better Auth adds the ``__Secure-`` prefix on HTTPS and drops it otherwise, so
    the name differs between local development and production. One dependency owns
    that knowledge instead of eight route signatures repeating it — and the
    signature suffix is stripped here too, so no route can forget to.
    """
    return session_token_from_cookie(secure or plain)


def _mount_request_response(app: FastAPI, cap: AnyCapability, auth: PrincipalResolver) -> None:
    async def handler(
        request: Request,
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
    ) -> dict[str, object]:
        tenant_id = await _resolve(auth, x_api_key, session_token)
        scoped = _scope(await _request_payload(request), tenant_id, cap)
        validated = _validate(cap, scoped)
        # Capabilities whose input model has no `tenant_id` field (MetricDefinition —
        # the tenant is deliberately never trusted from the body) get the resolved
        # tenant out-of-band instead. Without this the metrics runtime fell back to a
        # tenant chosen at startup and served it to every caller.
        scope = _tenant_scope(tenant_id)
        try:
            if scope is None:
                result = cap.handler(validated)
            else:
                with scope:
                    result = cap.handler(validated)
        except ValueError as exc:
            # A handler rejecting its input is the CALLER being wrong, not us. These
            # surfaced as unhandled exceptions — a 500 — which reads as "valuemaxx is
            # broken" for what is usually one bad field, and buries the message that
            # says which one.
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return result.model_dump(mode="json")

    app.post(f"/{cap.name}", name=cap.name)(handler)


def _mount_async_job(
    app: FastAPI, cap: AnyCapability, auth: PrincipalResolver, jobs: JobStore
) -> None:
    async def submit(
        request: Request,
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
    ) -> dict[str, str]:
        tenant_id = await _resolve(auth, x_api_key, session_token)
        scoped = _scope(await _request_payload(request), tenant_id, cap)
        model = _validate(cap, scoped)

        def work() -> dict[str, object]:
            return cap.handler(model).model_dump(mode="json")

        return {"job_id": jobs.submit(tenant_id, work)}

    app.post(f"/{cap.name}", name=cap.name, status_code=202)(submit)


def _mount_webhook(
    app: FastAPI, cap: AnyCapability, auth: PrincipalResolver, webhook_secret: bytes
) -> None:
    async def receiver(
        request: Request,
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
        x_signature: str | None = Header(default=None),
    ) -> dict[str, object]:
        tenant_id = await _resolve(auth, x_api_key, session_token)
        raw_body = await request.body()
        try:
            verify_signature(webhook_secret, raw_body, x_signature or "")
        except WebhookSignatureError as exc:
            # Reject BEFORE parsing — the handler is never called on a bad signature.
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        scoped = _scope(_parse_raw(raw_body), tenant_id, cap)
        result = cap.handler(_validate(cap, scoped))
        return result.model_dump(mode="json")

    app.post(f"/{cap.name}", name=cap.name)(receiver)


def _mount_streaming(app: FastAPI, cap: AnyCapability, auth: PrincipalResolver) -> None:
    async def stream(
        request: Request,
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
    ) -> StreamingResponse:
        tenant_id = await _resolve(auth, x_api_key, session_token)
        scoped = _scope(await _request_payload(request), tenant_id, cap)
        result = cap.handler(_validate(cap, scoped))
        body = json.dumps(result.model_dump(mode="json"))

        def events() -> Iterator[str]:
            yield f"data: {body}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    app.post(f"/{cap.name}", name=cap.name)(stream)


def mount_otlp_collector_route(app: FastAPI, registry: Registry, auth: PrincipalResolver) -> None:
    """Mount ``POST /v1/traces`` — the real OTLP/HTTP collector for SDK spans.

    The SDK's ``@opentelemetry/exporter-trace-otlp-http`` posts a standard OTLP-JSON
    ``ExportTraceServiceRequest`` here, authenticated with the per-tenant ingest key
    in the ``x-valuemaxx-ingest-key`` header (the OTLP exporter cannot HMAC-sign, so
    this is key-auth like every other ingest path; ``x-api-key`` is accepted as a
    fallback for non-OTLP callers). Each span's ``gen_ai.*``/``ai_margin.*``
    attributes are decoded to a flat map and persisted as a CostEvent via the bound
    capture runtime. Returns the OTLP-conventional empty ``partialSuccess`` body.
    """

    async def collect(
        request: Request,
        x_valuemaxx_ingest_key: str | None = Header(default=None),
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
    ) -> dict[str, object]:
        tenant_id = await _resolve(auth, x_valuemaxx_ingest_key or x_api_key, session_token)
        body = _parse_raw(await request.body())
        attribute_maps = otlp_json_to_attribute_maps(body)
        try:
            ingest_attribute_maps(registry, TenantId(UUID(tenant_id)), attribute_maps)
        except IngestNotWiredError as exc:
            # The collector is mounted but no persistence runtime is bound — surface
            # it loudly (503) rather than 200-acking spans we silently dropped.
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        # OTLP success: an empty body (no partialSuccess) means every span was accepted.
        return {}

    app.post("/v1/traces", name="otlp_collect")(collect)


def mount_jobs_route(app: FastAPI, auth: PrincipalResolver, jobs: JobStore) -> None:
    """Mount the shared ``GET /jobs/{job_id}`` poll route (tenant-scoped)."""

    async def poll(
        job_id: str,
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
    ) -> dict[str, object]:
        tenant_id = await _resolve(auth, x_api_key, session_token)
        try:
            return jobs.get(tenant_id, job_id)
        except JobNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    app.get("/jobs/{job_id}", name="poll_job")(poll)


# Stripe's meter-event window: late REAL outcomes (a deal closing weeks later) fit
# inside 35 days; a timestamp from years past or the future is a caller clock bug,
# and silently accepting it buries the outcome in a metric window nobody queries.
_OUTCOME_MAX_AGE = timedelta(days=35)
_OUTCOME_MAX_SKEW = timedelta(minutes=5)


def _validated_occurred_at(raw: object) -> str:
    """The event timestamp to store: validated when supplied, now() otherwise."""
    if raw is None:
        return datetime.now(tz=UTC).isoformat()
    if not isinstance(raw, str):
        raise HTTPException(status_code=422, detail="occurred_at must be an ISO datetime")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="occurred_at must be an ISO datetime") from exc
    if parsed.tzinfo is None:
        raise HTTPException(status_code=422, detail="occurred_at must be timezone-aware")
    now = datetime.now(tz=UTC)
    if parsed < now - _OUTCOME_MAX_AGE or parsed > now + _OUTCOME_MAX_SKEW:
        raise HTTPException(
            status_code=422,
            detail=(
                "occurred_at outside the acceptance window (35 days back to 5 minutes forward)"
            ),
        )
    return parsed.isoformat()


def mount_eval_run_route(app: FastAPI) -> None:
    """`POST /start_eval_run` — a customer's CI claiming the job it was dispatched.

    A FIXED TRANSPORT ROUTE, not a capability projection, and for the same reason the
    OTLP collector is one: it does not fit the capability shape. Every capability route
    resolves a tenant from an API key or a console session, and this caller has neither
    by design — a long-lived valuemaxx credential sitting in a customer's repository is
    exactly what an OIDC token exists to avoid.

    So the OIDC token IS the authentication, and it is also what establishes the tenant:
    the request says which experiment it wants and never which tenant it belongs to.
    Verification happens inside ``starter``, before anything is looked up.

    The starter is read from ``app.state`` per request rather than captured here,
    because it is built at startup from the store bridge, which does not exist yet when
    routes are mounted. Absent one the route 404s: a deployment that has not wired eval
    running should say the feature is off, not fail as though it were on.
    """

    async def handler(request: Request) -> dict[str, object]:
        starter: EvalRunStarter | None = getattr(request.app.state, "eval_run_starter", None)
        if starter is None:
            raise HTTPException(status_code=404, detail="eval running is not configured")
        payload = await _request_payload(request)
        oidc = payload.get("oidc")
        experiment_id = payload.get("experiment_id")
        if not isinstance(oidc, str) or not oidc:
            raise HTTPException(status_code=422, detail="'oidc' is required")
        if not isinstance(experiment_id, str) or not experiment_id:
            raise HTTPException(status_code=422, detail="'experiment_id' is required")
        try:
            result = starter.start(oidc=oidc, experiment_id=experiment_id)
        except (EvalDispatchDeniedError, GithubOidcInvalidError) as exc:
            # One shape for every refusal. A caller must not be able to learn whether an
            # experiment exists, or whether a repository is bound, by reading the error.
            raise HTTPException(status_code=403, detail="not authorized for this run") from exc
        return result.model_dump(mode="json")

    app.post("/start_eval_run", name="start_eval_run")(handler)


def mount_eval_result_route(app: FastAPI) -> None:
    """`POST /record_eval_run` — a customer's CI reporting what its suite produced.

    The mirror of :func:`mount_eval_run_route`, and a fixed transport route for the same
    reason: the only caller is a runner with no API key and no console session. It
    authenticates with the job token it was handed, which resolves to exactly one job
    and therefore to exactly one tenant — the run cannot tell us whose it is, and is
    never asked to.

    A token that resolves to nothing, and a job already reported, get the same refusal.
    A run may be reported once: a second result would silently overwrite the first
    comparison, and nothing downstream could tell which one it was reading.
    """

    async def handler(
        request: Request, authorization: str | None = Header(default=None)
    ) -> dict[str, object]:
        reporter: EvalResultReporter | None = getattr(
            request.app.state, "eval_result_reporter", None
        )
        if reporter is None:
            raise HTTPException(status_code=404, detail="eval reporting is not configured")
        token = (authorization or "").removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(status_code=401, detail="a job token is required")
        try:
            result = reporter.report(job_token=token, payload=await _request_payload(request))
        except EvalDispatchDeniedError as exc:
            raise HTTPException(status_code=403, detail="not authorized for this run") from exc
        return result.model_dump(mode="json")

    app.post("/record_eval_run", name="record_eval_run")(handler)


def mount_github_setup_route(app: FastAPI, auth: PrincipalResolver, console_path: str) -> None:
    """`GET /v1/github/setup` — where GitHub sends someone after they install the App.

    The tenant comes from the CONSOLE SESSION, never from the query string: the person
    linking is whoever is signed in, and they may only link to their own workspace.

    The `installation_id` in that query string is not authenticated, so it is proved
    rather than trusted. GitHub sends a `code` beside it; the linker exchanges that for
    a user token and checks the installation against what that user can actually see.
    Without it anyone could attach another company's repositories to their own
    workspace and dispatch workflows into repositories they do not own.

    Answers with a redirect rather than JSON, because a person's browser lands here.
    """

    async def handler(
        request: Request,
        installation_id: str = "",
        code: str = "",
        setup_action: str = "",
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
    ) -> Response:
        del setup_action
        tenant_id = await _resolve(auth, x_api_key, session_token)
        linker: GithubSetupLinker | None = getattr(request.app.state, "github_setup_linker", None)
        if linker is None:
            raise HTTPException(status_code=404, detail="github installs are not configured")
        if not installation_id or not code:
            # Without the code there is no way to prove ownership, and linking on the
            # id alone is the exact hole this route exists to close.
            return RedirectResponse(f"{console_path}?github=missing_code", status_code=303)
        try:
            linker.link(
                tenant_id=TenantId(UUID(tenant_id)),
                installation_id=installation_id,
                code=code,
            )
        except ValueError:
            # A resolved tenant that is not a UUID is a misconfigured key map, not a
            # caller error; it must not read as "that installation is not yours".
            raise HTTPException(status_code=500, detail="tenant is not a valid id") from None
        except GithubInstallNotOwnedError:
            return RedirectResponse(f"{console_path}?github=not_yours", status_code=303)
        return RedirectResponse(f"{console_path}?github=linked", status_code=303)

    app.get("/v1/github/setup", name="github_setup")(handler)


def mount_github_install_route(app: FastAPI, secret: bytes | None) -> None:
    """`POST /v1/github/installation` — GitHub telling us what an installation covers.

    A fixed transport route, like the OTLP collector: GitHub has no valuemaxx API key
    and never will. What authenticates the delivery is the App's webhook signature over
    the RAW bytes, verified before anything is parsed — a reserialized body would not
    match, so a tampered one is rejected and nothing downstream sees it.

    The delivery carries no tenant, and cannot: GitHub does not know about them. It
    acquires one by installation id, which the authenticated install callback recorded
    (`link_github_installation`). An installation nobody linked is a recorded drop with
    a reason, not a guess and not a 500 — the same shape the connection layer uses for
    an unattributable third-party event.

    Absent a secret the route is unmounted: verifying nothing would make this an
    unauthenticated write of which repositories a tenant has.
    """
    if secret is None:
        return

    async def handler(
        request: Request,
        x_hub_signature_256: str | None = Header(default=None),
        x_github_event: str | None = Header(default=None),
    ) -> dict[str, object]:
        raw_body = await request.body()
        # GitHub sends `sha256=<hex>`; the digest is over these exact bytes.
        signature = (x_hub_signature_256 or "").removeprefix("sha256=")
        try:
            verify_signature(secret, raw_body, signature)
        except WebhookSignatureError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

        linker: GithubInstallLinker | None = getattr(
            request.app.state, "github_install_linker", None
        )
        if linker is None:
            raise HTTPException(status_code=404, detail="github installs are not configured")
        # Events other than the two that report repositories are acknowledged and
        # ignored: GitHub retries anything it does not get a 2xx for, and a 4xx on a
        # `ping` would look like a broken integration in their UI.
        if x_github_event not in {"installation", "installation_repositories"}:
            return {"accepted": False, "reason": "event_ignored"}
        return linker.record(raw_body.decode("utf-8", errors="replace"))

    app.post("/v1/github/installation", name="github_installation")(handler)


def mount_outcome_alias_route(app: FastAPI, registry: Registry, auth: PrincipalResolver) -> None:
    """`POST /outcome` — the one-line outcome call, no SDK required.

    `bind_outcome` takes a full `OutcomeEvent`: ids, timestamps, signal class, binding
    envelope, honesty fields. That is the right internal contract and the wrong thing
    to hand a user writing a curl. This alias accepts the four things a caller actually
    knows — name, and one of run_id / entity keys, plus optional value and signal —
    and synthesizes the rest, so recording an outcome is one line instead of a schema
    exercise.

    The tier stays null on the way in: the backend cascade decides it and revalidates
    the run. A caller can assert what happened, never how much to trust the link.
    """
    cap = next((c for c in registry.all() if c.name == "bind_outcome"), None)
    if cap is None:  # pragma: no cover - registry always carries it
        return

    async def handler(
        request: Request,
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
        baggage: str | None = Header(default=None),
        strict: bool = False,
    ) -> dict[str, object]:
        tenant_id = await _resolve(auth, x_api_key, session_token)
        payload = await _request_payload(request)
        name = payload.get("name")
        if not isinstance(name, str) or not name:
            raise HTTPException(status_code=422, detail="'name' is required")

        run_id = payload.get("run_id")
        entity = payload.get("entity")
        occurred_at = _validated_occurred_at(payload.get("occurred_at"))
        if strict and not (isinstance(run_id, str) and run_id) and not entity:
            # Segment-style discipline, opt-in: an event with neither join key will
            # never attach to any spend, and this caller asked to be told loudly
            # rather than record a row that reads as data.
            raise HTTPException(
                status_code=422,
                detail="strict mode: one of run_id or entity is required",
            )
        entity_keys: list[list[str]] = []
        if isinstance(entity, dict):
            entity_raw = cast("dict[str, object]", entity)
            entity_keys = [[key, str(value)] for key, value in entity_raw.items()]
        # The caller's `identifier` becomes the event id, so the store's upsert is
        # the dedup: an at-least-once sender (waitUntil replay, webhook retry) that
        # repeats an identifier overwrites its own row instead of inflating the
        # denominator. No identifier keeps today's random id.
        identifier = payload.get("identifier")
        event_id = (
            f"oe_{identifier}" if isinstance(identifier, str) and identifier else f"oe_{uuid4()}"
        )
        event: dict[str, object] = {
            "tenant_id": tenant_id,
            "id": event_id,
            "name": name,
            "signal_class": payload.get("signal") or "outcome_confirmed",
            "value": payload.get("value"),
            "occurred_at": occurred_at,
            "binding": {
                "run_id": run_id if isinstance(run_id, str) and run_id else None,
                "tier": None,
                "bound_by": None,
            },
            "entity_keys": entity_keys,
            "correlation_id": payload.get("correlation_id"),
            "source": payload.get("source") or "rest",
            # The declared lag rides in `raw` because it describes how to MATCH this
            # event, not the business fact itself — see cascade._declared_window.
            "raw": {**(_as_dict(payload.get("raw")) or {}), **_window_hint(payload)},
        }
        validated = _validate(cap, event)
        with attribution_request_scope(baggage=baggage):
            result = cap.handler(validated)
        return _with_attachment(
            result.model_dump(mode="json"),
            had_run_id=isinstance(run_id, str) and bool(run_id),
            had_entity=bool(entity_keys),
        )

    app.post("/outcome", name="outcome_alias")(handler)


def _window_hint(payload: dict[str, object]) -> dict[str, object]:
    """Translate the caller's `entity_window_days` into the resolver's seconds hint.

    Days on the wire because that is the unit a human reasons about a sales cycle in;
    seconds internally because the resolver divides by it. A non-numeric or
    non-positive value yields no hint at all, so the outcome is still recorded and
    simply matched with the default window — losing a real business fact over a
    malformed optional field would be exactly backwards.
    """
    raw = payload.get("entity_window_days")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
        return {}
    return {"entity_window_seconds": float(raw) * 86_400.0}


def _with_attachment(
    body: dict[str, object], *, had_run_id: bool, had_entity: bool
) -> dict[str, object]:
    """Say plainly whether the event attached to any spend, and if not, why.

    The contract is already uniform — one endpoint, one body, every field but `name`
    optional. What was NOT uniform is the answer: an outcome that carried a join key
    and failed to match returned a response byte-identical to one sent with no join
    key at all. Both are a 200 with a null tier, so both read as success, and the
    orphan stays invisible until someone notices the denominator is too small weeks
    later.

    So the shape of the request never varies and the shape of the reply never varies
    either — it always carries `attached`, `attachment` and, when unattached, a
    `hint` naming what the CALLER can change. A reason the caller cannot act on is
    just a different way of saying nothing.
    """
    attached = body.get("run_id") is not None
    if attached:
        attachment = "run_id" if had_run_id else "entity"
        hint = ""
    elif had_entity:
        attachment = "entity_unmatched"
        hint = (
            "No run carried that entity key inside the binding window. Send the "
            "run_id you used on the LLM calls, or POST /v1/alias if the entity is "
            "known by a different id there."
        )
    elif had_run_id:
        attachment = "run_unmatched"
        hint = (
            "No spend was captured under that run_id. Check it matches the "
            "x-vmx-run-id sent on the LLM calls for this unit."
        )
    else:
        attachment = "none"
        hint = (
            "The event carried neither run_id nor entity, so it can never attach to "
            "spend. Send run_id (preferred) or entity. Use ?strict=true to make this "
            "a 422 instead."
        )
    return {**body, "attached": attached, "attachment": attachment, "hint": hint}


def mount_entity_alias_route(app: FastAPI, auth: PrincipalResolver, now: NowFn) -> None:
    """`POST /v1/alias` — two entity keys are the same entity.

    The hole this closes: a session that spends real money while anonymous and only
    becomes a known lead afterwards. Every span it produced carries the anonymous key,
    so an outcome naming the lead joins none of them, and the spend is orphaned.

    Aliases apply at QUERY time; nothing stored is rewritten. A span keeps recording
    what the caller actually sent, and a claim that arrives months later still re-joins
    the history it refers to.
    """

    async def handler(
        request: Request,
        x_api_key: str | None = Header(default=None),
        session_token: str | None = Depends(read_session_token),
    ) -> dict[str, object]:
        tenant_id = await _resolve(auth, x_api_key, session_token)
        # Resolved per request: the store opens during lifespan, after routes mount.
        aliases = cast("EntityAliasWriter | None", getattr(request.app.state, "aliases", None))
        if aliases is None:
            raise HTTPException(status_code=503, detail="alias store is not wired")
        payload = await _request_payload(request)
        source = _entity_key(payload.get("from"), "from")
        target = _entity_key(payload.get("to"), "to")
        if source == target:
            # Not an error worth failing a retry over, but recording a self-edge
            # would add a claim that says nothing.
            return {"status": "ignored", "reason": "from and to are the same key"}
        # `tenant_id` is a UUID column, not a string: the resolver returns text and the
        # store rejects it. Converted here, as every other tenant-scoped route does.
        try:
            scoped = TenantId(UUID(tenant_id))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="tenant is not a UUID") from exc
        await aliases.append(scoped, EntityAlias(source=source, target=target), now())
        return {"status": "recorded", "from": list(source), "to": list(target)}

    app.post("/v1/alias", name="entity_alias")(handler)


def _entity_key(raw: object, field: str) -> tuple[str, str]:
    """Read a `{type: value}` object as one entity key.

    Exactly one pair: an alias is a claim about ONE identity. Accepting several would
    silently assert every cross-pairing between them, which is a much larger claim
    than the caller wrote.
    """
    if not isinstance(raw, dict):
        raise HTTPException(
            status_code=422,
            detail=f"'{field}' must be an object with exactly one entity key",
        )
    pairs = cast("dict[str, object]", raw)
    if len(pairs) != 1:
        raise HTTPException(
            status_code=422,
            detail=f"'{field}' must be an object with exactly one entity key",
        )
    key, value = next(iter(pairs.items()))
    if not key or value is None or str(value) == "":
        raise HTTPException(status_code=422, detail=f"'{field}' has an empty entity key")
    return (key, str(value))


def mount_capabilities(
    app: FastAPI,
    registry: Registry,
    *,
    auth: PrincipalResolver,
    jobs: JobStore,
    webhook_secret: bytes,
) -> None:
    """Project every ``Surface.API`` capability onto a route by its mode."""
    has_async = False
    for cap in registry.for_surface(Surface.API):
        if cap.mode is Mode.REQUEST_RESPONSE:
            _mount_request_response(app, cap, auth)
        elif cap.mode is Mode.ASYNC_JOB:
            _mount_async_job(app, cap, auth, jobs)
            has_async = True
        elif cap.mode is Mode.WEBHOOK_INBOUND:
            _mount_webhook(app, cap, auth, webhook_secret)
        elif cap.mode is Mode.STREAMING:
            _mount_streaming(app, cap, auth)
    if has_async:
        mount_jobs_route(app, auth, jobs)
    # The OTLP/HTTP collector is a fixed transport route (not a capability projection):
    # the SDK's exporter posts raw OTLP-JSON, which has no capability input model.
    mount_otlp_collector_route(app, registry, auth)
    mount_outcome_alias_route(app, registry, auth)
    mount_entity_alias_route(app, auth, lambda: datetime.now(UTC))


__all__ = [
    "mount_capabilities",
    "mount_entity_alias_route",
    "mount_jobs_route",
    "mount_otlp_collector_route",
]
