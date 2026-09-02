"""Running a customer's own eval suite against one candidate, in our sandbox.

The second gate's impure half. :func:`~valuemaxx.eval.gate.decide_eval_gate` decides
what the result means; this assembles the run: find the uploaded suite, mint a job that
addresses two arms, launch it in the sandbox, and hand back the verdict.

**Every failure here becomes a non-result, never an exception and never a fail.** A
missing suite, an unreachable sandbox, a runner that will not start — none of those say
anything about the candidate. They must not read as "the cheaper model broke it", which
would let ordinary infrastructure noise block every saving a team could make. They also
must not read as a pass: the loop treats a non-result as blocking, so an unverified
candidate is never recommended.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol

from valuemaxx.core import AtmError
from valuemaxx.domain.eval import CustomerEvalJob, EvalGateOutcome, EvalJobArm
from valuemaxx.eval.gate import decide_eval_gate
from valuemaxx.eval.job_token import derive_job_token
from valuemaxx.eval.runner import run_eval_job
from valuemaxx.eval.sandbox import SandboxLauncher

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from decimal import Decimal

    from valuemaxx.domain.eval import ProviderKeyRef
    from valuemaxx.domain.optimization import OptimizationControlPolicy
    from valuemaxx.eval.sandbox import SandboxClient
    from valuemaxx.server.store_bridge import SyncEvalArtifactRepository

_LOG = logging.getLogger(__name__)

_INCUMBENT = "incumbent"
_CANDIDATE = "candidate"


def _identity_of(model: str) -> str:
    """A stable 64-hex identity for an arm that differs only by model.

    The general :func:`compute_config_identity` hashes a system template, tools and
    serving parameters — none of which this gate varies or even sees. For an eval-gate
    arm the config difference IS the model, so hashing the model name is the honest
    identity rather than a placeholder.
    """
    return hashlib.sha256(f"eval-arm:{model}".encode()).hexdigest()


class PolicyPublisher(Protocol):
    """Tells the gateway which arms it may serve, and withdraws them afterwards.

    Injected for the usual reason — no HTTP in a decision path — but also because the
    gateway is deliberately a separate deployment. The control plane PUSHES here rather
    than the gateway pulling, so the backend never sits on the customer's request path.
    """

    def publish(self, policy: Mapping[str, object]) -> None: ...

    def withdraw(self) -> None: ...


@dataclass(frozen=True, slots=True)
class SandboxEvalGate:
    """Runs the customer's suite for one candidate and reports what it found."""

    artifacts: SyncEvalArtifactRepository
    sandbox: SandboxClient
    #: Publishes the arms to the gateway for the duration of the run. Optional: without
    #: one the gateway can only serve a statically configured experiment, so an
    #: autonomous run would address arms nobody told it about and BOTH arms would
    #: silently serve the incumbent — a perfect false parity. The gate refuses to run
    #: rather than produce that.
    policies: PolicyPublisher | None
    gateway_url: str
    result_url: str
    job_secret: str
    #: How far below the incumbent's pass rate a candidate may sit and still clear.
    margin: Decimal
    #: Turns the policy's sealed key reference into the plaintext the gateway needs.
    #: Optional: without it the arms carry no credential and the suite fails to
    #: authenticate, which is a stated non-result rather than a silent pass.
    resolve_key: Callable[[ProviderKeyRef], str] | None = None
    #: The provider route the arms are addressed on. One provider per experiment,
    #: because an arm address names exactly one.
    provider: str = "anthropic"
    #: How long a job may stay open. The sandbox caps the run itself; this bounds the
    #: job record, so a crashed gate does not leave one open forever.
    job_ttl_hours: int = 6

    def __call__(
        self,
        policy: OptimizationControlPolicy,
        candidate_model: str,
        cycle_id: str,
    ) -> EvalGateOutcome:
        """Run the suite for ``candidate_model`` and return the verdict.

        The tenant comes from the policy rather than a separate argument: a policy is
        tenant-scoped, and passing the two independently invites them to disagree.
        """
        tenant_id = policy.tenant_id
        artifact = self.artifacts.get_for_call_site(tenant_id, policy.call_site_id)
        if artifact is None:
            # Evals are ON for this call site but nobody uploaded a suite. Stated
            # plainly rather than passed: the customer asked for this gate.
            return EvalGateOutcome(
                evaluated=False, passed=None, reason="no_uploaded_suite_for_call_site"
            )

        if self.policies is None:
            # Refusing beats running. With no way to tell the gateway about these arms,
            # the candidate arm would be served the incumbent's model and the suite
            # would report a flawless, meaningless parity.
            return EvalGateOutcome(
                evaluated=False, passed=None, reason="no_policy_publisher_configured"
            )

        job_id = f"gate-{cycle_id}"
        job_token = derive_job_token(secret=self.job_secret, job_id=job_id)
        job = CustomerEvalJob(
            tenant_id=tenant_id,
            job_id=job_id,
            experiment_id=cycle_id,
            call_site_id=policy.call_site_id,
            arms=(
                EvalJobArm(
                    variant=_INCUMBENT, config_identity=_identity_of(policy.incumbent_model)
                ),
                EvalJobArm(variant=_CANDIDATE, config_identity=_identity_of(candidate_model)),
            ),
            gateway_url=self.gateway_url,
            result_url=self.result_url,
            deadline=datetime.now(UTC) + timedelta(hours=self.job_ttl_hours),
        )
        # The arms only exist while this runs. Withdrawn in a `finally` so a crashed
        # run does not leave a gateway rewriting requests for an experiment that ended.
        self.policies.publish(
            _policy_for(
                job_token=job_token,
                cycle_id=cycle_id,
                call_site_id=policy.call_site_id,
                incumbent_model=policy.incumbent_model,
                candidate_model=candidate_model,
                provider=self.provider,
                provider_key=self._provider_key(policy),
            )
        )
        try:
            result = run_eval_job(
                job,
                spec=artifact.spec,
                job_token=job_token,
                launch=SandboxLauncher(
                    artifact=artifact, gateway_url=self.gateway_url, client=self.sandbox
                ),
            )
        finally:
            self.policies.withdraw()

        outcome = decide_eval_gate(result, margin=self.margin)
        _LOG.info(
            "customer eval gate for %s candidate=%s: evaluated=%s passed=%s reason=%s",
            policy.call_site_id,
            candidate_model,
            outcome.evaluated,
            outcome.passed,
            outcome.reason,
        )
        return outcome

    def _provider_key(self, policy: OptimizationControlPolicy) -> str | None:
        """The plaintext key for this experiment's provider, or None.

        A missing or unresolvable key is NOT fatal here. The run proceeds without one
        and the suite fails to authenticate, which surfaces as a stated non-result the
        customer can act on — better than an exception that reads as our infrastructure
        breaking when the actual problem is a key they need to save.
        """
        if self.resolve_key is None:
            return None
        ref = next((r for r in policy.provider_key_refs if r.provider == self.provider), None)
        if ref is None:
            return None
        try:
            return self.resolve_key(ref)
        except (KeyError, ValueError):
            _LOG.warning(
                "could not resolve the %s key for call site %s; the arms will run "
                "without a credential and the suite will say so",
                self.provider,
                policy.call_site_id,
            )
            return None


__all__ = ["EvalGateError", "HttpPolicyPublisher", "PolicyPublisher", "SandboxEvalGate"]


def _policy_for(
    *,
    job_token: str,
    cycle_id: str,
    call_site_id: str,
    incumbent_model: str,
    candidate_model: str,
    provider: str,
    provider_key: str | None = None,
) -> dict[str, object]:
    """The gateway policy that makes these two arms addressable.

    The incumbent arm carries an EMPTY patch — it is the config the customer already
    runs, so there is nothing to change. Only the candidate arm names a model.

    ``sourceModel`` is the gate that stops the swap applying to calls the experiment is
    not about. A suite whose own grader runs through the same base URL would otherwise
    have its judge quietly swapped for the candidate too, and the run would be scoring
    itself with a different model than it thinks.
    """
    published: dict[str, object] = {
        "experimentId": cycle_id,
        "jobToken": job_token,
        "provider": provider,
        "callSiteId": call_site_id,
        "sourceModel": incumbent_model,
        "arms": [
            {"variant": _INCUMBENT, "patch": {}},
            {"variant": _CANDIDATE, "patch": {"model": candidate_model}},
        ],
    }
    if provider_key is not None:
        # The sandbox holds no credentials, so the gateway attaches this on the
        # customer's behalf for arms carrying THIS job token. It lives in the gateway's
        # memory for the length of one experiment and goes when the policy is withdrawn.
        published["providerKey"] = provider_key
    return published


@dataclass(frozen=True, slots=True)
class HttpPolicyPublisher:
    """Publishes the arms to a running gateway over HTTP.

    Failures RAISE. A publish that silently failed would leave the suite addressing
    arms the gateway knows nothing about, and both arms would serve the incumbent — a
    flawless parity that means nothing. The gate turns that into a non-result, which is
    the honest outcome; quietly measuring nothing is not.
    """

    gateway_url: str
    control_key: str
    timeout: float = 15.0

    def publish(self, policy: Mapping[str, object]) -> None:
        """Install ``policy`` as the gateway's current experiment."""
        self._call("PUT", json.dumps(dict(policy)).encode())

    def withdraw(self) -> None:
        """Return the gateway to whatever it was configured with."""
        self._call("DELETE", None)

    def _call(self, method: str, body: bytes | None) -> None:
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            f"{self.gateway_url.rstrip('/')}/v1/experiment_policy",
            data=body,
            method=method,
            headers={
                "content-type": "application/json",
                "x-valuemaxx-control-key": self.control_key,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                response.read()
        except urllib.error.HTTPError as exc:
            raise EvalGateError(f"gateway refused the policy {method}: {exc.code}") from exc
        except OSError as exc:
            raise EvalGateError(f"could not reach the gateway to {method} a policy: {exc}") from exc


class EvalGateError(AtmError):
    """The gate could not be set up, so no comparison was possible."""
