"""Handing a customer's CI the job it asked for, once it has proved who it is."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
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
from valuemaxx.eval.job_token import derive_job_token
from valuemaxx.eval.start_run import build_eval_run_payload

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
    return EvalJobRecord(
        tenant_id=_TENANT,
        job_id="job_1",
        experiment_id="exp_1",
        call_site_id="cs_1",
        token_hash="a" * 64,
        arms=(
            EvalJobArm(variant="incumbent", config_identity="a" * 64),
            EvalJobArm(variant="candidate", config_identity="b" * 64),
        ),
        status=EvalJobStatus.ISSUED,
        issued_at=_NOW,
        deadline=_NOW + timedelta(minutes=45),
    )


def _payload(**over: object):  # noqa: ANN202 - a test helper
    kwargs: dict[str, object] = {
        "claims": _CLAIMS,
        "binding": _binding(),
        "job": _job(),
        "secret": _SECRET,
        "gateway_url": "https://gw.valuemaxx.com",
        "result_url": "https://api.valuemaxx.com/v1/eval-runs/job_1",
    }
    kwargs.update(over)
    return build_eval_run_payload(**kwargs)  # type: ignore[arg-type]


def test_a_verified_workflow_gets_the_job_its_runner_needs() -> None:
    payload = _payload()
    assert payload.spec.command == ("bun", "run", "eval")
    assert payload.job.job_id == "job_1"
    assert {arm.variant for arm in payload.job.arms} == {"incumbent", "candidate"}


def test_the_token_is_derived_so_it_was_never_stored_to_be_leaked() -> None:
    assert _payload().job_token == derive_job_token(secret=_SECRET, job_id="job_1")


def test_another_repository_gets_nothing() -> None:
    """The claim is signature-verified, so this is the real boundary, not a formality."""
    with pytest.raises(EvalDispatchDeniedError, match="repository"):
        _payload(claims={**_CLAIMS, "repository_id": "99999"})


def test_another_workflow_in_the_same_repository_gets_nothing() -> None:
    with pytest.raises(EvalDispatchDeniedError, match="workflow"):
        _payload(
            claims={
                **_CLAIMS,
                "workflow_ref": "acme/app/.github/workflows/deploy.yml@refs/heads/main",
            }
        )


def test_a_run_from_a_branch_gets_nothing() -> None:
    with pytest.raises(EvalDispatchDeniedError, match="branch"):
        _payload(
            claims={
                **_CLAIMS,
                "ref": "refs/heads/wip",
                "workflow_ref": "acme/app/.github/workflows/valuemaxx-eval.yml@refs/heads/wip",
            }
        )


def test_a_repository_with_no_binding_gets_nothing() -> None:
    """Authorized as a workflow, but nobody ever wired evals for it."""
    with pytest.raises(EvalDispatchDeniedError, match="no eval binding"):
        _payload(binding=None)


def test_an_experiment_with_no_open_job_gets_nothing() -> None:
    """A job already reported must not be handed out twice."""
    with pytest.raises(EvalDispatchDeniedError, match="no open job"):
        _payload(job=None)
