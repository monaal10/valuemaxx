"""The server's own wiring of the two endpoints a customer's CI talks to."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from valuemaxx.core.eval import (
    EvalBaseUrlEnv,
    EvalJobArm,
    EvalJobRecord,
    EvalJobStatus,
    EvalOutputFormat,
    EvalRepoBinding,
    EvalRunnerSpec,
)
from valuemaxx.core.ids import TenantId
from valuemaxx.eval.dispatch_auth import EvalDispatchDeniedError
from valuemaxx.eval.job_token import derive_job_token, job_token_hash
from valuemaxx.server.eval_runs import OidcEvalRunStarter, TokenEvalResultReporter

if TYPE_CHECKING:
    from collections.abc import Mapping

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_SECRET = "s" * 40

_CLAIMS: dict[str, object] = {
    "iss": "https://token.actions.githubusercontent.com",
    "aud": "valuemaxx-eval",
    "repository": "acme/app",
    "repository_id": "12345",
    "workflow_ref": "acme/app/.github/workflows/valuemaxx-eval.yml@refs/heads/main",
    "ref": "refs/heads/main",
}


def _binding() -> EvalRepoBinding:
    return EvalRepoBinding(
        tenant_id=_TENANT,
        call_site_id="cs_1",
        repository="acme/app",
        repository_id="12345",
        default_branch="main",
        spec=EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=1800,
        ),
        confirmed_at=_NOW,
    )


def _job() -> EvalJobRecord:
    token = derive_job_token(secret=_SECRET, job_id="job_1")
    return EvalJobRecord(
        tenant_id=_TENANT,
        job_id="job_1",
        experiment_id="exp_1",
        call_site_id="cs_1",
        token_hash=job_token_hash(token),
        arms=(
            EvalJobArm(variant="incumbent", config_identity="a" * 64),
            EvalJobArm(variant="candidate", config_identity="b" * 64),
        ),
        status=EvalJobStatus.ISSUED,
        issued_at=_NOW,
        deadline=_NOW + timedelta(minutes=45),
    )


class _Bindings:
    def resolve_by_repository_id(self, repository_id: str) -> EvalRepoBinding | None:
        return _binding() if repository_id == "12345" else None


class _Jobs:
    def __init__(self) -> None:
        self.closed: list[str] = []
        self.job: EvalJobRecord | None = _job()

    def get_for_experiment(self, tenant_id: TenantId, experiment_id: str) -> EvalJobRecord | None:
        del tenant_id
        return self.job if experiment_id == "exp_1" else None

    def resolve_by_token_hash(self, token_hash: str) -> EvalJobRecord | None:
        job = self.job
        return job if job is not None and job.token_hash == token_hash else None

    def mark_reported(self, tenant_id: TenantId, job_id: str) -> None:
        del tenant_id
        self.closed.append(job_id)


def _starter(jobs: _Jobs, *, claims: Mapping[str, object] | None = None) -> OidcEvalRunStarter:
    starter = OidcEvalRunStarter(
        bindings=_Bindings(),  # type: ignore[arg-type]
        jobs=jobs,  # type: ignore[arg-type]
        secret=_SECRET,
        gateway_url="https://gw.valuemaxx.com",
        result_url="https://api.valuemaxx.com/record_eval_run",
    )
    # Signature verification is exercised in packages/auth; here we pin the wiring, so
    # the verified-claims step is replaced rather than re-tested.
    starter._verified_claims = lambda _oidc, *, now: dict(claims or _CLAIMS)  # type: ignore[assignment, method-assign]
    return starter


def test_a_verified_workflow_is_handed_the_job_and_a_derived_token() -> None:
    payload = _starter(_Jobs()).start(oidc="jwt", experiment_id="exp_1")
    assert payload.spec.command == ("bun", "run", "eval")
    assert payload.job_token == derive_job_token(secret=_SECRET, job_id="job_1")
    assert payload.job.gateway_url == "https://gw.valuemaxx.com"


def test_a_repository_with_no_binding_is_refused() -> None:
    starter = _starter(_Jobs(), claims={**_CLAIMS, "repository_id": "99999"})
    with pytest.raises(EvalDispatchDeniedError):
        starter.start(oidc="jwt", experiment_id="exp_1")


def test_reporting_resolves_the_tenant_from_the_token_not_the_body() -> None:
    """The payload's own tenant claim is never trusted; the token established it."""
    jobs = _Jobs()
    token = derive_job_token(secret=_SECRET, job_id="job_1")
    arm: dict[str, object] = {
        "variant": "incumbent",
        "cases": [{"case_id": "c1", "passed": True, "assertions": []}],
    }
    other = {**arm, "variant": "candidate"}
    out = TokenEvalResultReporter(jobs=jobs).report(  # type: ignore[arg-type]
        job_token=token,
        payload=json.loads(
            json.dumps({"tenant_id": str(uuid4()), "job_id": "someone-elses", "arms": [arm, other]})
        ),
    )
    assert out.decided is True
    assert jobs.closed == ["job_1"]


def test_an_unknown_token_reports_nothing() -> None:
    jobs = _Jobs()
    with pytest.raises(EvalDispatchDeniedError):
        TokenEvalResultReporter(jobs=jobs).report(job_token="wrong", payload={})  # type: ignore[arg-type]
    assert jobs.closed == []


def test_a_deployment_that_cannot_count_served_arms_says_so() -> None:
    """`arms_verified=False` is not the same as the check passing.

    The variant a span carries is not yet persisted queryably, so this deployment
    cannot answer "did the gateway serve both arms". Reporting that plainly is the
    difference between a caveat and a false parity presented as a result.
    """
    jobs = _Jobs()
    arm: dict[str, object] = {
        "variant": "incumbent",
        "cases": [{"case_id": "c1", "passed": True, "assertions": []}],
    }
    out = TokenEvalResultReporter(jobs=jobs).report(  # type: ignore[arg-type]
        job_token=derive_job_token(secret=_SECRET, job_id="job_1"),
        payload={"arms": [arm, {**arm, "variant": "candidate"}]},
    )
    assert out.decided is True
    assert out.arms_verified is False


def test_a_deployment_that_can_count_them_runs_the_guard() -> None:
    jobs = _Jobs()
    arm: dict[str, object] = {
        "variant": "incumbent",
        "cases": [{"case_id": "c1", "passed": True, "assertions": []}],
    }
    reporter = TokenEvalResultReporter(
        jobs=jobs,  # type: ignore[arg-type]
        served_counts=lambda _tenant, _experiment: {"incumbent": 4, "candidate": 0},
    )
    out = reporter.report(
        job_token=derive_job_token(secret=_SECRET, job_id="job_1"),
        payload={"arms": [arm, {**arm, "variant": "candidate"}]},
    )
    assert out.arms_verified is True
    assert out.not_evaluated == "arm_unserved"
