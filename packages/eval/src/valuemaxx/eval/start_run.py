"""Assemble the payload a runner needs for one job.

Pure. The caller has already established the tenant — a sandbox executor because the
sandbox is ours, a CI runner because it presented the tenant's ingest key — so there is
no identity work left to do here.

Every failure is the same shape: nothing is handed back. A caller must not be able to
learn whether an experiment exists by watching which error it gets.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from valuemaxx.domain.eval import CustomerEvalJob, EvalRunPayload
from valuemaxx.eval.errors import EvalRunUnavailableError
from valuemaxx.eval.job_token import derive_job_token

if TYPE_CHECKING:
    from valuemaxx.domain.eval import EvalJobRecord, EvalRepoBinding


def build_eval_run_payload(
    *,
    binding: EvalRepoBinding | None,
    job: EvalJobRecord | None,
    secret: str,
    gateway_url: str,
    result_url: str,
) -> EvalRunPayload:
    """Return the payload a verified workflow may run, or refuse.

    Args:
        binding: the confirmed eval binding for this call site, if any.
        job: the still-open job for the requested experiment, if any.
        secret: the server-side secret job tokens are derived from.
        gateway_url: the gateway the runner points its base URLs at.
        result_url: where the runner posts what it produced.

    Returns:
        Everything the runner needs, and nothing else.

    Raises:
        EvalRunUnavailableError: this call site has no confirmed suite, or the
            experiment has no open job.
    """
    if binding is None:
        raise EvalRunUnavailableError("no confirmed eval suite for this call site")
    if job is None:
        raise EvalRunUnavailableError("no open job for this experiment")

    return EvalRunPayload(
        job=CustomerEvalJob(
            tenant_id=job.tenant_id,
            job_id=job.job_id,
            experiment_id=job.experiment_id,
            call_site_id=job.call_site_id,
            arms=job.arms,
            gateway_url=gateway_url,
            result_url=result_url,
            deadline=job.deadline,
        ),
        spec=binding.spec,
        job_token=derive_job_token(secret=secret, job_id=job.job_id),
    )


__all__ = ["build_eval_run_payload"]
