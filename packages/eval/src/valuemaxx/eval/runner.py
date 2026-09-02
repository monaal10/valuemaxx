"""Run a customer's own eval command once per arm, and report what happened.

This is what executes inside the customer's CI. It never reads their source, never
rewrites their eval files, and never holds their provider keys — those stay in their
CI secrets and are used by their own code. The only thing it changes is the ENVIRONMENT
the command runs in: one base-url variable per arm, pointing at the gateway, with the
arm encoded in the URL (see :mod:`valuemaxx.eval.runner.arm_base_url`).

Subprocess execution and file reading are INJECTED as a ``launch`` callable, following
``reconciliation.provider_api``'s injected-``post`` pattern. The decision logic here is
pure and testable without a shell, and the impure half lives in one small adapter.

The rules that keep a run honest:

* **A broken run is a non-result, never a failing candidate.** A non-zero exit, a
  timeout, or output we cannot parse all return ``not_evaluated`` with a reason. If a
  flaky runner read as "the cheaper model broke it", CI noise would silently block
  every saving a team could make.
* **The harness's own cache must be off.** This is the failure that a real run found.
  promptfoo caches responses keyed on the prompt and the provider config it can SEE —
  and our model swap happens at the gateway, invisible to it. So the second arm replays
  the first arm's cached responses, the candidate model is never called, and the two
  arms agree perfectly. A cached run is not a comparison; it is a guaranteed false
  parity, which is the most expensive possible way to be wrong.
* **A partly-red suite is still a valid control.** Both arms run the same commit
  against the same fixtures, so a case that is broken for reasons unrelated to the
  model is broken identically on both sides and cancels in the pairing. Only a suite
  that passes NOTHING on the incumbent is useless — that is a suite which does not run
  against their current configuration, not a model verdict.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol

from valuemaxx.core import MANAGED_PROVIDER_KEY
from valuemaxx.domain.eval import (
    CustomerEvalRunResult,
    EvalArmResult,
    EvalNotEvaluatedReason,
    EvalOutputFormat,
)
from valuemaxx.eval.errors import UnsupportedEvalFormatError
from valuemaxx.eval.result_adapters import parse_eval_output

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from valuemaxx.domain.eval import CustomerEvalJob, EvalCaseResult, EvalRunnerSpec


@dataclass(frozen=True, slots=True)
class LaunchResult:
    """What running the customer's command produced.

    ``output`` is the CONTENT of the harness's output file, or ``None`` when the file
    is absent — which is a different failure from a file that parsed badly, and is
    reported as such.
    """

    exit_code: int
    output: str | None
    timed_out: bool


class EvalLauncher(Protocol):
    """Runs one argv in one environment and returns what it produced."""

    def __call__(
        self,
        *,
        command: tuple[str, ...],
        env: dict[str, str],
        timeout_seconds: int,
    ) -> LaunchResult: ...


# Environment that switches off a harness's response cache. Without it the second arm
# replays the first arm's responses and every candidate looks identical to the
# incumbent — see the module docstring.
#
# We can only do this for harnesses we know. A bespoke harness with its own cache would
# still produce a false parity, and the general guard for that is at the gateway: an arm
# that served ZERO requests never ran, and is reported `arm_unserved` rather than graded.
_CACHE_OFF: Final[Mapping[EvalOutputFormat, Mapping[str, str]]] = {
    EvalOutputFormat.PROMPTFOO: {"PROMPTFOO_CACHE_ENABLED": "false"},
    EvalOutputFormat.VALUEMAXX: {},
}


def cache_disabling_env(output_format: EvalOutputFormat) -> Mapping[str, str]:
    """Return the environment that turns off ``output_format``'s response cache."""
    return _CACHE_OFF[output_format]


# What each provider's SDK reads its key from. Set to the managed placeholder in a
# sandbox: most clients refuse to make a request at all when this is unset, so without
# it the gateway never sees a call to attach the real key to.
_KEY_ENV: Final[Mapping[str, str]] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


def managed_key_env(providers: Iterable[str]) -> dict[str, str]:
    """The placeholder key variables for ``providers``.

    The value is a sentinel, not a credential. It exists only so a harness will make
    the request; the gateway recognises it and swaps in the customer's own key. A
    provider we have no variable name for gets nothing rather than a guess — a wrong
    variable would be silently ignored and look like the swap failing.
    """
    return {
        _KEY_ENV[provider]: MANAGED_PROVIDER_KEY for provider in providers if provider in _KEY_ENV
    }


def arm_base_url(gateway_url: str, job_token: str, variant: str, provider: str) -> str:
    """Return the base URL that addresses one arm on one provider route.

    The arm rides in the path because a base URL is the only thing this runner can set
    on a harness it does not own — no SDK exposes an env var for adding a header. The
    provider segment must be there too: the SDK appends its own ``/v1/...`` suffix, and
    without a provider route in between the gateway has nothing to match.
    """
    return f"{gateway_url.rstrip('/')}/x/{job_token}/{variant}/{provider}"


def run_eval_job(
    job: CustomerEvalJob,
    *,
    spec: EvalRunnerSpec,
    job_token: str,
    launch: EvalLauncher,
    base_env: Mapping[str, str] | None = None,
) -> CustomerEvalRunResult:
    """Run ``job``'s command once per arm and return the paired result.

    Args:
        job: the dispatched job, naming the arms and the gateway.
        spec: the customer's command, output file and format.
        job_token: the short-lived token that scopes the arm URLs to this job.
        launch: runs one argv in one environment (injected; the impure seam).
        base_env: the environment to start from, before the per-arm base URLs.

    Returns:
        A decided run carrying both arms, or a ``not_evaluated`` run with the reason.
    """
    arms: list[EvalArmResult] = []
    for arm in job.arms:
        env = dict(base_env or {})
        env.update(cache_disabling_env(spec.output_format))
        # See `managed_key_env`: a sandbox holds no credential, and a harness that
        # refuses to call without one never reaches the gateway that would supply it.
        env.update(managed_key_env(base.provider for base in spec.base_urls))
        for base_url in spec.base_urls:
            env[base_url.env_var] = arm_base_url(
                job.gateway_url, job_token, arm.variant, base_url.provider
            )

        launched = launch(
            command=tuple(spec.command), env=env, timeout_seconds=spec.timeout_seconds
        )
        if launched.timed_out:
            return _unevaluated(job, EvalNotEvaluatedReason.TIMED_OUT)
        if launched.exit_code != 0 or launched.output is None:
            return _unevaluated(job, EvalNotEvaluatedReason.DISPATCH_FAILED)
        try:
            cases = parse_eval_output(spec.output_format.value, launched.output)
        except UnsupportedEvalFormatError:
            return _unevaluated(job, EvalNotEvaluatedReason.UNSUPPORTED_FORMAT)
        arms.append(EvalArmResult(variant=arm.variant, cases=cases))

    return _paired(job, arms)


def verify_arms_served(
    result: CustomerEvalRunResult, *, served_counts: Mapping[str, int]
) -> CustomerEvalRunResult:
    """Reject a run whose arms did not actually reach the gateway.

    This is the general guard against a false parity. We can switch off promptfoo's
    response cache because we know its name; a bespoke harness with its own cache — or
    one that ignored the base-url variable entirely — would hand back two
    perfect-looking arms while the candidate model was never called. Only the gateway
    can settle that, because only the gateway sees what was actually served.

    A missing count is treated as zero. Absent evidence that an arm ran is not evidence
    that it ran, and the expensive mistake here is believing a comparison that did not
    happen.

    Args:
        result: the run to check.
        served_counts: requests the gateway served, per variant.

    Returns:
        ``result`` unchanged, or a ``not_evaluated`` run naming ``arm_unserved``. A run
        that already failed keeps its original reason — the first reason is the true
        one, and a timeout must not be relabelled as an unserved arm.
    """
    if not result.decided:
        return result
    if all(served_counts.get(arm.variant, 0) > 0 for arm in result.arms):
        return result
    return CustomerEvalRunResult(
        tenant_id=result.tenant_id,
        job_id=result.job_id,
        arms=(),
        not_evaluated=EvalNotEvaluatedReason.ARM_UNSERVED,
    )


def _paired(job: CustomerEvalJob, arms: Sequence[EvalArmResult]) -> CustomerEvalRunResult:
    paired = _shared_case_ids(arms)
    if not paired:
        return _unevaluated(job, EvalNotEvaluatedReason.NO_PAIRED_CASES)
    if not _any_incumbent_pass(arms, paired):
        return _unevaluated(job, EvalNotEvaluatedReason.INCUMBENT_SUITE_RED)
    return CustomerEvalRunResult(tenant_id=job.tenant_id, job_id=job.job_id, arms=tuple(arms))


def _shared_case_ids(arms: Sequence[EvalArmResult]) -> frozenset[str]:
    if not arms:
        return frozenset()
    shared = frozenset(case.case_id for case in arms[0].cases)
    for arm in arms[1:]:
        shared &= frozenset(case.case_id for case in arm.cases)
    return shared


def _any_incumbent_pass(arms: Sequence[EvalArmResult], paired: frozenset[str]) -> bool:
    """Whether the first (incumbent) arm passed anything it was compared on.

    Nothing passing means the suite does not run against the customer's CURRENT
    configuration — a broken suite, not evidence about a candidate.
    """
    incumbent: Sequence[EvalCaseResult] = arms[0].cases
    return any(case.passed for case in incumbent if case.case_id in paired)


def _unevaluated(job: CustomerEvalJob, reason: EvalNotEvaluatedReason) -> CustomerEvalRunResult:
    return CustomerEvalRunResult(
        tenant_id=job.tenant_id, job_id=job.job_id, arms=(), not_evaluated=reason
    )
