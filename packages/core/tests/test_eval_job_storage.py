"""What must be stored for a customer's CI to fetch and run a job."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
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

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)


def _spec() -> EvalRunnerSpec:
    return EvalRunnerSpec(
        command=("bun", "run", "eval"),
        output_path="out.json",
        output_format=EvalOutputFormat.PROMPTFOO,
        base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
        timeout_seconds=1800,
    )


def _binding(**over: object) -> EvalRepoBinding:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "call_site_id": "cs_1",
        "repository": "acme/app",
        "repository_id": "12345",
        "default_branch": "main",
        "spec": _spec(),
        "confirmed_at": _NOW,
    }
    kwargs.update(over)
    return EvalRepoBinding(**kwargs)  # type: ignore[arg-type]


def _job(**over: object) -> EvalJobRecord:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "job_id": "job_1",
        "experiment_id": "exp_1",
        "call_site_id": "cs_1",
        "token_hash": "a" * 64,
        "arms": (
            EvalJobArm(variant="incumbent", config_identity="a" * 64),
            EvalJobArm(variant="candidate", config_identity="b" * 64),
        ),
        "status": EvalJobStatus.ISSUED,
        "issued_at": _NOW,
        "deadline": _NOW,
    }
    kwargs.update(over)
    return EvalJobRecord(**kwargs)  # type: ignore[arg-type]


def test_a_binding_records_the_numeric_repo_id_not_just_its_name() -> None:
    """A repository name can be renamed, freed and re-registered by someone else.

    The OIDC check compares the numeric id, so it has to be what was stored.
    """
    binding = _binding()
    assert binding.repository_id == "12345"
    assert binding.repository == "acme/app"


def test_a_binding_carries_the_command_a_human_confirmed() -> None:
    assert _binding().spec.command == ("bun", "run", "eval")


def test_the_job_token_is_never_stored_only_its_hash() -> None:
    """The token authorizes serving an arm. Storing it makes a database read enough."""
    fields = set(EvalJobRecord.model_fields)
    forbidden = {"token", "job_token", "secret", "gateway_token"}
    assert not fields & forbidden
    assert "token_hash" in fields


def test_a_token_hash_must_look_like_one() -> None:
    with pytest.raises(ValidationError):
        _job(token_hash="not-a-hash")


def test_a_job_needs_two_distinctly_named_arms() -> None:
    with pytest.raises(ValidationError):
        _job(arms=(EvalJobArm(variant="only", config_identity="a" * 64),))
    with pytest.raises(ValidationError):
        _job(
            arms=(
                EvalJobArm(variant="same", config_identity="a" * 64),
                EvalJobArm(variant="same", config_identity="b" * 64),
            )
        )


def test_a_job_starts_issued_and_can_only_be_reported_once() -> None:
    """A second result for one job would silently overwrite the first comparison."""
    job = _job()
    assert job.status is EvalJobStatus.ISSUED
    reported = job.reported()
    assert reported.status is EvalJobStatus.REPORTED
    with pytest.raises(ValueError, match="already reported"):
        reported.reported()
