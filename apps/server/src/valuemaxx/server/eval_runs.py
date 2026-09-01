"""Wiring the two endpoints a customer's CI talks to.

Both are fixed transport routes rather than capability projections, because their one
caller has no API key and no console session by design — a long-lived valuemaxx
credential sitting in a customer's repository is what an OIDC token exists to avoid.

:class:`OidcEvalRunStarter` turns a workflow's OIDC token into the job it may run.
:class:`TokenEvalResultReporter` accepts what that run produced, authenticated by the
job token the exchange handed back.

The order inside the starter is the security story, and it is why this assembly is
separate from the pure logic it calls:

1. Verify the token's SIGNATURE. Until that succeeds every claim is attacker-controlled
   text, so nothing is looked up and nothing is derived.
2. Resolve the tenant from the verified ``repository_id``. The run never says whose it
   is; it can only prove which repository it ran in.
3. Authorize the claims against what that repository's binding says.
4. Only then derive a job token.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, Protocol, cast
from urllib.parse import urlencode

from valuemaxx.auth.github_oidc import verify_github_oidc
from valuemaxx.core.eval import CustomerEvalRunResult
from valuemaxx.eval.capabilities import (
    RecordEvalRunInput,
    RecordEvalRunOutput,
    record_eval_run_handler,
)
from valuemaxx.eval.dispatch_auth import GITHUB_OIDC_ISSUER, EvalDispatchDeniedError
from valuemaxx.eval.github_install import (
    GithubInstallEventError,
    repos_from_installation_event,
)
from valuemaxx.eval.github_setup import (
    GithubInstallNotOwnedError,
    assert_installation_owned,
    repos_from_user_installation,
)
from valuemaxx.eval.job_token import job_token_hash
from valuemaxx.eval.start_run import build_eval_run_payload

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from valuemaxx.core.eval import EvalRunPayload
    from valuemaxx.core.ids import TenantId
    from valuemaxx.server.store_bridge import (
        SyncEvalJobRepository,
        SyncEvalRepoBindingRepository,
        SyncGithubInstallRepository,
    )

_LOG = logging.getLogger(__name__)

JWKS_URL: Final[str] = f"{GITHUB_OIDC_ISSUER}/.well-known/jwks"

# Long enough that a busy fleet is not refetching constantly, short enough that a key
# GitHub publishes is usable quickly. A `kid` we have never seen refetches immediately
# regardless, which is what actually makes rotation work.
_JWKS_TTL_SECONDS: Final[float] = 600.0


@dataclass
class _JwksCache:
    """GitHub's published key set, refetched on expiry or on an unknown key id."""

    _keys: dict[str, object] = field(default_factory=lambda: cast("dict[str, object]", {}))
    _fetched_at: float = 0.0

    def get(self, *, now: float, force: bool = False) -> Mapping[str, object]:
        if force or not self._keys or now - self._fetched_at > _JWKS_TTL_SECONDS:
            self._keys = _fetch_jwks()
            self._fetched_at = now
        return self._keys


def _fetch_jwks() -> dict[str, object]:
    with urllib.request.urlopen(JWKS_URL, timeout=10) as response:
        payload: object = json.loads(response.read().decode("utf-8"))
    return cast("dict[str, object]", payload) if isinstance(payload, dict) else {}


@dataclass
class OidcEvalRunStarter:
    """Hands a verified workflow the job it was dispatched to run."""

    bindings: SyncEvalRepoBindingRepository
    jobs: SyncEvalJobRepository
    secret: str
    gateway_url: str
    result_url: str
    _jwks: _JwksCache = field(default_factory=_JwksCache)

    def start(self, *, oidc: str, experiment_id: str) -> EvalRunPayload:
        """Verify, resolve, authorize, then hand back the job. In that order."""
        now = time.time()
        claims = self._verified_claims(oidc, now=now)

        repository_id = claims.get("repository_id")
        # Resolving on a non-string would look up `None` and could match a malformed
        # row; a claim that is not a string is simply not a repository id.
        binding = (
            self.bindings.resolve_by_repository_id(repository_id)
            if isinstance(repository_id, str)
            else None
        )
        job = (
            self.jobs.get_for_experiment(binding.tenant_id, experiment_id)
            if binding is not None
            else None
        )
        return build_eval_run_payload(
            claims=claims,
            binding=binding,
            job=job,
            secret=self.secret,
            gateway_url=self.gateway_url,
            result_url=self.result_url,
        )

    def _verified_claims(self, oidc: str, *, now: float) -> Mapping[str, object]:
        """Verify against the cached key set, refetching once for an unknown key id.

        A key GitHub has just published is unknown to a cache that is still inside its
        TTL, so a single forced refetch is the difference between rotation being
        seamless and every customer's job failing until the TTL lapses.
        """
        try:
            return verify_github_oidc(oidc, jwks=self._jwks.get(now=now), now=now)
        except Exception:
            _LOG.info("oidc verification failed on cached keys; refetching once")
            return verify_github_oidc(oidc, jwks=self._jwks.get(now=now, force=True), now=now)


@dataclass
class TokenEvalResultReporter:
    """Accepts a reported run, authenticated by the job token it was handed.

    ``served_counts`` answers "did the gateway actually serve both arms" and is the
    general guard against a false parity — a harness whose cache we did not know to
    switch off returns two perfect-looking arms while the candidate was never called.
    It is INJECTED and may be absent, because the variant a span carries is not yet
    persisted in a queryable form. Absent, the check does not run and the result says
    so (``arms_verified=False``) rather than reporting a pass it could not confirm.
    """

    jobs: SyncEvalJobRepository
    served_counts: Callable[[TenantId, str], Mapping[str, int]] | None = None

    def report(self, *, job_token: str, payload: Mapping[str, object]) -> RecordEvalRunOutput:
        """Record what a run produced, and close the job.

        The token resolves to exactly one job and therefore to exactly one tenant, so
        the payload's own tenant claim is never trusted — it is overwritten with the one
        the token established, the same rule every capability route follows.
        """
        job = self.jobs.resolve_by_token_hash(job_token_hash(job_token))
        if job is None:
            raise EvalDispatchDeniedError("unknown job token")

        result = CustomerEvalRunResult.model_validate_json(
            json.dumps({**payload, "tenant_id": str(job.tenant_id), "job_id": job.job_id})
        )
        recorded = record_eval_run_handler(
            RecordEvalRunInput(
                tenant_id=str(job.tenant_id),
                job_id=job.job_id,
                result=result,
                served_counts=(
                    None
                    if self.served_counts is None
                    else dict(self.served_counts(job.tenant_id, job.experiment_id))
                ),
            )
        )
        # Closed AFTER the result is graded: a failure while grading must leave the job
        # open to be reported again, not consumed by an attempt that produced nothing.
        self.jobs.mark_reported(job.tenant_id, job.job_id)
        return recorded


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class GithubInstallLinker:
    """Records what a signed GitHub installation delivery reports.

    The delivery has no tenant and cannot have one — GitHub does not know about them —
    so it acquires one by installation id, which the authenticated install callback
    recorded first. An installation nobody linked is dropped with a reason rather than
    guessed at: writing rows for it would let anyone who can forge a signature decide
    which repositories a tenant has.
    """

    installs: SyncGithubInstallRepository
    now: Callable[[], datetime] = _utc_now

    def record(self, event: str) -> dict[str, object]:
        """Upsert the repositories the event names, under the tenant that linked it."""
        try:
            installation_id = _installation_id(event)
        except GithubInstallEventError as exc:
            return {"accepted": False, "reason": "unreadable_event", "detail": str(exc)}

        tenant = self.installs.resolve_tenant(installation_id)
        if tenant is None:
            # Recorded, tenant-less, with a reason - never a 500, and never a guess.
            _LOG.info(
                "github installation %s is not linked to any workspace; dropping",
                installation_id,
            )
            return {"accepted": False, "reason": "installation_not_linked"}

        repos = repos_from_installation_event(event, tenant_id=tenant, now=self.now())
        for repo in repos:
            self.installs.upsert(tenant, repo)
        return {"accepted": True, "repositories": [repo.repository for repo in repos]}


def _installation_id(event: str) -> str:
    """Read just the installation id, before a tenant exists to validate anything else."""
    payload: object = json.loads(event) if event.strip() else None
    if not isinstance(payload, dict):
        raise GithubInstallEventError("installation event must be a JSON object")
    installation = cast("dict[str, object]", payload).get("installation")
    if not isinstance(installation, dict):
        raise GithubInstallEventError("event carries no installation object")
    identifier = cast("dict[str, object]", installation).get("id")
    if identifier is None or isinstance(identifier, bool):
        raise GithubInstallEventError("event carries no installation id")
    return str(identifier)


GITHUB_TOKEN_URL: Final[str] = "https://github.com/login/oauth/access_token"
GITHUB_API: Final[str] = "https://api.github.com"


class GithubHttp(Protocol):
    """The two GitHub reads the setup link needs, injected rather than imported."""

    def post_form(self, url: str, data: Mapping[str, str]) -> str: ...

    def get(self, url: str, token: str) -> str: ...


@dataclass
class UrllibGithubHttp:
    """The production implementation of :class:`GithubHttp`."""

    timeout: float = 10.0

    def post_form(self, url: str, data: Mapping[str, str]) -> str:
        body = urlencode(dict(data)).encode()
        request = urllib.request.Request(
            url, data=body, headers={"accept": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return response.read().decode("utf-8")

    def get(self, url: str, token: str) -> str:
        request = urllib.request.Request(
            url,
            headers={
                "accept": "application/vnd.github+json",
                "authorization": f"Bearer {token}",
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return response.read().decode("utf-8")


@dataclass
class GithubSetupLinker:
    """Links an installation to a workspace, after proving the user owns it.

    The Setup URL carries ``installation_id`` in a query string, which is not
    authenticated. So the ``code`` beside it is exchanged for a USER token, and the
    installation is checked against what that user can actually see. Without that step
    anyone could attach another company's repositories to their own workspace and then
    dispatch workflows into repositories they do not own.

    The tenant comes from the console session, never from the request body: the person
    linking is whoever is signed in, and they may only link to their own workspace.
    """

    client_id: str
    client_secret: str
    installs: SyncGithubInstallRepository
    http: GithubHttp = field(default_factory=UrllibGithubHttp)
    now: Callable[[], datetime] = _utc_now

    def link(self, *, tenant_id: TenantId, installation_id: str, code: str) -> list[str]:
        """Record the installation's repositories, or refuse.

        Returns:
            The repositories recorded, for the console to show back.

        Raises:
            GithubInstallNotOwnedError: the user cannot see this installation, or
                GitHub's answer could not be read — an unreadable answer is a refusal,
                never a silent yes.
        """
        token = self._user_token(code)
        assert_installation_owned(
            self.http.get(f"{GITHUB_API}/user/installations", token), installation_id
        )
        repositories = self.http.get(
            f"{GITHUB_API}/user/installations/{installation_id}/repositories", token
        )
        repos = repos_from_user_installation(
            repositories,
            tenant_id=tenant_id,
            installation_id=installation_id,
            now=self.now(),
        )
        for repo in repos:
            self.installs.upsert(tenant_id, repo)
        return [repo.repository for repo in repos]

    def _user_token(self, code: str) -> str:
        """Exchange the setup redirect's code for a user-to-server token."""
        raw = self.http.post_form(
            GITHUB_TOKEN_URL,
            {"client_id": self.client_id, "client_secret": self.client_secret, "code": code},
        )
        try:
            payload: object = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise GithubInstallNotOwnedError("GitHub's token response was not JSON") from exc
        token = (
            cast("dict[str, object]", payload).get("access_token")
            if isinstance(payload, dict)
            else None
        )
        if not isinstance(token, str) or not token:
            # GitHub answers a bad code with 200 and an `error` field, so an absent
            # token is the failure signal rather than a status code.
            raise GithubInstallNotOwnedError("GitHub did not return a user token for that code")
        return token
