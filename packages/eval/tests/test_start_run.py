"""Handing a customer's CI the job it asked for, once it has proved who it is."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalBaseUrlEnv,
    EvalJobArm,
    EvalJobRecord,
    EvalJobStatus,
    EvalOutputFormat,
    EvalRepoBinding,
    EvalRunnerSpec,
)
from valuemaxx.eval.errors import EvalRunUnavailableError
from valuemaxx.eval.job_token import derive_job_token
from valuemaxx.eval.start_run import build_eval_run_payload

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)
_SECRET = "s" * 40


def _binding() -> EvalRepoBinding:
    return EvalRepoBinding(
        tenant_id=_TENANT,
        call_site_id="cs_1",
        source="acme/app",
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
        "binding": _binding(),
        "job": _job(),
        "secret": _SECRET,
        "gateway_url": "https://gw.valuemaxx.dev",
        "result_url": "https://api.valuemaxx.dev/v1/eval-runs/job_1",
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


def test_a_call_site_with_no_confirmed_suite_gets_nothing() -> None:
    """Nothing was ever confirmed, so there is nothing to run."""
    with pytest.raises(EvalRunUnavailableError, match="no confirmed eval suite"):
        _payload(binding=None)


def test_an_experiment_with_no_open_job_gets_nothing() -> None:
    """A job already reported must not be handed out twice."""
    with pytest.raises(EvalRunUnavailableError, match="no open job"):
        _payload(job=None)
