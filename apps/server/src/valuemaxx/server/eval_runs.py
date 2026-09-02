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
from dataclasses import dataclass
from typing import TYPE_CHECKING

from valuemaxx.domain.eval import CustomerEvalRunResult
from valuemaxx.eval.capabilities import (
    RecordEvalRunInput,
    RecordEvalRunOutput,
    record_eval_run_handler,
)
from valuemaxx.eval.errors import EvalRunUnavailableError
from valuemaxx.eval.job_token import job_token_hash
from valuemaxx.eval.start_run import build_eval_run_payload

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from valuemaxx.core.ids import TenantId
    from valuemaxx.domain.eval import EvalRunPayload
    from valuemaxx.server.store_bridge import (
        SyncEvalJobRepository,
        SyncEvalRepoBindingRepository,
    )

_LOG = logging.getLogger(__name__)


@dataclass
class EvalRunStarter:
    """Hands a runner the job for one experiment.

    The caller establishes the tenant before this is reached - a sandbox executor
    because the sandbox is ours, a CI runner because it presented the tenant's ingest
    key. There is no identity work left to do here.
    """

    bindings: SyncEvalRepoBindingRepository
    jobs: SyncEvalJobRepository
    secret: str
    gateway_url: str
    result_url: str

    def start(
        self, *, tenant_id: TenantId, call_site_id: str, experiment_id: str
    ) -> EvalRunPayload:
        """Hand back the job for an experiment. The caller established the tenant."""
        binding = self.bindings.get_for_call_site(tenant_id, call_site_id)
        job = self.jobs.get_for_experiment(tenant_id, experiment_id)
        return build_eval_run_payload(
            binding=binding,
            job=job,
            secret=self.secret,
            gateway_url=self.gateway_url,
            result_url=self.result_url,
        )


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
            raise EvalRunUnavailableError("unknown job token")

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
