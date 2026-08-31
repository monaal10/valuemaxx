"""Hand a customer's CI the job it asked for, once it has proved which repository it is.

This is the single authorization point for starting a run. It is deliberately pure: the
OIDC token's SIGNATURE is verified by the caller (``valuemaxx.auth.verify_github_oidc``,
which needs cryptography and has no business being installed on a customer's CI runner),
and what arrives here are already-verified claims plus what the database says.

The order matters and is the whole security story:

1. The caller verifies the token's signature. Until that succeeds the claims are
   attacker-controlled text.
2. The repository id in those claims resolves the tenant — the run cannot tell us who it
   is, it can only prove which repository it ran in.
3. :func:`~valuemaxx.eval.dispatch_auth.authorize_eval_dispatch` checks the claims
   against what that repository's binding actually says.
4. Only then is a job token derived and returned.

Every failure is the same shape — nothing is handed back — so a caller cannot learn
whether an experiment exists by watching which error it gets.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from valuemaxx.core.eval import CustomerEvalJob, EvalRunPayload
from valuemaxx.eval.dispatch_auth import EvalDispatchDeniedError, authorize_eval_dispatch
from valuemaxx.eval.job_token import derive_job_token

if TYPE_CHECKING:
    from collections.abc import Mapping

    from valuemaxx.core.eval import EvalJobRecord, EvalRepoBinding


def build_eval_run_payload(
    *,
    claims: Mapping[str, object],
    binding: EvalRepoBinding | None,
    job: EvalJobRecord | None,
    secret: str,
    gateway_url: str,
    result_url: str,
) -> EvalRunPayload:
    """Return the payload a verified workflow may run, or refuse.

    Args:
        claims: the VERIFIED claims of the workflow's OIDC token.
        binding: the eval binding for the repository those claims name, if any.
        job: the still-open job for the requested experiment, if any.
        secret: the server-side secret job tokens are derived from.
        gateway_url: the gateway the runner points its base URLs at.
        result_url: where the runner posts what it produced.

    Returns:
        Everything the runner needs, and nothing else.

    Raises:
        EvalDispatchDeniedError: the claims do not authorize this repository, this
            workflow or this branch; the repository has no eval binding; or the
            experiment has no open job.
    """
    if binding is None:
        raise EvalDispatchDeniedError("no eval binding for this repository")

    # Checked BEFORE anything is derived or returned: a denial must cost nothing and
    # reveal nothing.
    authorize_eval_dispatch(
        claims=claims,
        expected_repository_id=binding.repository_id,
        expected_default_branch=binding.default_branch,
    )

    if job is None:
        raise EvalDispatchDeniedError("no open job for this experiment")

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
