"""The customer-eval job and result contract — shapes that cannot lie about a run.

A customer's eval suite is a second substrate for the optimization loop, alongside
replayed production traffic. We never execute their suite: we dispatch a JOB into an
environment they already have (their CI), and receive a typed RESULT. These are those
two shapes, and the invariants they enforce are the ones that stop a run from claiming
more than it measured.

* **Two distinctly named arms, or no job.** One arm compares nothing, and a duplicate
  variant makes "which arm served this request" unanswerable — a corrupted comparison
  rather than a near miss.
* **A result either decides or says why it did not.** ``not_evaluated`` carries a
  reason and no arms; a completed run carries arms with at least one case both of them
  ran. An empty result with no reason, or a reason alongside gradeable arms, is
  unrepresentable rather than merely discouraged.
* **Only paired cases are evidence.** A case one arm ran and the other did not is
  reported, never compared.
* **A rubric assertion is not an exact check.** A customer's deterministic assertion
  earns the ``customer_eval`` rung; an ``llm-rubric`` assertion is an LLM grading an
  LLM and drops to ``llm_judge``. A suite grades at its weakest assertion, and neither
  rung can ever reach ``reliable`` — passing their suite proves their PROXY for the
  outcome held, not that the outcome held.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from pydantic import Field, model_validator
from valuemaxx.core.base import StrictModel, TenantScopedModel
from valuemaxx.core.enums import LABEL_SOURCE_STRENGTH, LabelSource
from valuemaxx.domain.eval.paths import ensure_safe_relative_path


class EvalAssertionKind(StrEnum):
    """What decided an assertion — arithmetic, or a model's opinion."""

    DETERMINISTIC = "deterministic"
    RUBRIC = "rubric"


class EvalOutputFormat(StrEnum):
    """The harness output shapes an adapter can read.

    A closed vocabulary, so a job naming a format we cannot parse is rejected when the
    job is built rather than after the customer's CI has already spent the money.
    """

    PROMPTFOO = "promptfoo"
    VALUEMAXX = "valuemaxx"


class EvalBaseUrlEnv(StrictModel):
    """One SDK base-url variable, and the gateway provider route it must address.

    The provider segment is not optional. A base URL of ``/x/<token>/<variant>`` alone
    leaves the SDK appending ``/v1/messages``, which reaches no provider route and 404s
    — found by a real run, where the gateway refused it loudly instead of proxying it
    blind.
    """

    env_var: str = Field(min_length=1)
    provider: str = Field(min_length=1)


class EvalRunnerSpec(StrictModel):
    """How to run one customer's suite: their command, and where it writes its verdict.

    ``command`` is argv, never a shell string. It comes from a repo scan a human
    confirmed, and running it through a shell would make that confirmation a code
    execution surface for anything that later edited the stored command.
    """

    command: tuple[str, ...]
    output_path: str = Field(min_length=1)
    output_format: EvalOutputFormat
    base_urls: tuple[EvalBaseUrlEnv, ...]
    timeout_seconds: int = Field(gt=0)

    @model_validator(mode="after")
    def _runnable(self) -> EvalRunnerSpec:
        if not self.command:
            raise ValueError("a runner spec needs a command to run")
        # We fetch this path out of the sandbox after the run. A path that climbs out
        # of the working directory would turn that fetch into a read-anything
        # primitive against the sandbox, so it is refused where it is declared.
        ensure_safe_relative_path(self.output_path, what="output_path")
        if not self.base_urls:
            raise ValueError(
                "a runner spec needs at least one base-url env var; with none set, the "
                "suite would call the provider directly and both arms would be the incumbent"
            )
        return self


class EvalNotEvaluatedReason(StrEnum):
    """Why a dispatched run produced no comparison.

    Every one of these is a NON-result, never a failing candidate. A flaky runner or a
    red suite must not read as "the cheaper model broke it", or CI noise silently
    blocks every saving a team could make.
    """

    DISPATCH_FAILED = "dispatch_failed"
    TIMED_OUT = "timed_out"
    UNSUPPORTED_FORMAT = "unsupported_format"
    ARM_UNSERVED = "arm_unserved"
    INCUMBENT_SUITE_RED = "incumbent_suite_red"
    NO_PAIRED_CASES = "no_paired_cases"


# A case's rung follows its weakest assertion. A case the suite reported with no
# assertion detail is still the customer's own pass/fail, so it sits at customer_eval.
_ASSERTION_RUNG: Final[Mapping[EvalAssertionKind, LabelSource]] = {
    EvalAssertionKind.DETERMINISTIC: LabelSource.CUSTOMER_EVAL,
    EvalAssertionKind.RUBRIC: LabelSource.LLM_JUDGE,
}


class EvalJobArm(StrictModel):
    """One arm of the comparison: a variant name and the config that serves it."""

    variant: str = Field(min_length=1)
    config_identity: str = Field(pattern=r"^[0-9a-f]{64}$")


class CustomerEvalJob(TenantScopedModel):
    """A run we ask a customer's own environment to perform, and where to report it."""

    job_id: str = Field(min_length=1)
    experiment_id: str = Field(min_length=1)
    call_site_id: str = Field(min_length=1)
    arms: tuple[EvalJobArm, ...]
    gateway_url: str = Field(min_length=1)
    result_url: str = Field(min_length=1)
    deadline: datetime

    @model_validator(mode="after")
    def _needs_two_distinctly_named_arms(self) -> CustomerEvalJob:
        if len(self.arms) < 2:
            raise ValueError("a job needs at least two arms; one arm compares nothing")
        variants = [arm.variant for arm in self.arms]
        if len(set(variants)) != len(variants):
            raise ValueError(
                "arm variants must be distinct; the served arm is otherwise unknowable"
            )
        return self


class EvalRepoBinding(TenantScopedModel):
    """Where a call site's eval suite lives, and the command that runs it.

    Durable configuration, written once a human confirms what discovery proposed.
    Nothing can be run for a call site until this exists.

    ``source`` is a free-text label of where the suite came from — a repository name, an
    artifact digest, whatever the customer recognises. It is descriptive only: it is
    shown back to them and never used to authorize anything, because the thing that
    authorizes a run is the job token, not a name anybody could type.
    """

    call_site_id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    spec: EvalRunnerSpec
    confirmed_at: datetime


class EvalJobStatus(StrEnum):
    """Where a dispatched job is in its one-way life."""

    ISSUED = "issued"
    REPORTED = "reported"


class EvalJobRecord(TenantScopedModel):
    """One dispatched job, as we keep it while the customer's CI runs it.

    The job TOKEN is never stored — only its SHA-256. The token is what authorizes the
    gateway to serve an arm, so storing it would make read access to this table enough
    to serve yourself a candidate configuration. Same discipline as an ingest key or a
    connection's inbound URL.
    """

    job_id: str = Field(min_length=1)
    experiment_id: str = Field(min_length=1)
    call_site_id: str = Field(min_length=1)
    token_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    arms: tuple[EvalJobArm, ...]
    status: EvalJobStatus
    issued_at: datetime
    deadline: datetime

    @model_validator(mode="after")
    def _needs_two_distinctly_named_arms(self) -> EvalJobRecord:
        if len(self.arms) < 2:
            raise ValueError("a job needs at least two arms; one arm compares nothing")
        variants = [arm.variant for arm in self.arms]
        if len(set(variants)) != len(variants):
            raise ValueError(
                "arm variants must be distinct; the served arm is otherwise unknowable"
            )
        return self

    def reported(self) -> EvalJobRecord:
        """Mark this job reported. A job may be reported exactly once.

        A second result for one job would silently overwrite the first comparison, and
        nothing downstream could tell which run it was looking at.
        """
        if self.status is EvalJobStatus.REPORTED:
            raise ValueError(f"job {self.job_id!r} was already reported")
        return self.model_copy(update={"status": EvalJobStatus.REPORTED})


class EvalRunPayload(StrictModel):
    """Everything a customer's CI needs to run one job, and nothing else.

    This is the wire contract between the exchange endpoint and the runner: the runner
    reads exactly this. It carries the job token in plaintext because the runner must
    build arm URLs with it — which is why it is only ever produced after an OIDC token
    proved the caller is that repository's workflow, and travels only over TLS to it.
    """

    job: CustomerEvalJob
    spec: EvalRunnerSpec
    job_token: str = Field(min_length=1)
    cwd: str = "."
    env: Mapping[str, str] = Field(default_factory=dict)


class EvalAssertionResult(StrictModel):
    """One assertion's verdict, and what kind of thing decided it."""

    kind: EvalAssertionKind
    passed: bool
    detail: str | None = None


class EvalCaseResult(StrictModel):
    """One case's verdict on one arm."""

    case_id: str = Field(min_length=1)
    passed: bool
    score: float | None = Field(default=None, ge=0.0, le=1.0)
    assertions: tuple[EvalAssertionResult, ...] = ()

    @property
    def label_source(self) -> LabelSource:
        """This case's rung — the weakest of its assertions."""
        return min(
            (_ASSERTION_RUNG[assertion.kind] for assertion in self.assertions),
            key=LABEL_SOURCE_STRENGTH.__getitem__,
            default=LabelSource.CUSTOMER_EVAL,
        )


class EvalArmResult(StrictModel):
    """Everything one arm produced."""

    variant: str = Field(min_length=1)
    cases: tuple[EvalCaseResult, ...]

    @model_validator(mode="after")
    def _case_ids_are_distinct(self) -> EvalArmResult:
        ids = [case.case_id for case in self.cases]
        if len(set(ids)) != len(ids):
            raise ValueError("a case id appears twice in one arm; 'did it pass' is then ambiguous")
        return self


class EvalGateOutcome(StrictModel):
    """What a customer's own eval suite said about a candidate.

    Lives in core because an optimization cycle records it, and the decision that
    produces it lives in the eval package. ``passed is None`` is the load-bearing
    state: the gate reached no verdict, which is neither a pass nor a failing
    candidate, and must never be reported as either.
    """

    evaluated: bool
    passed: bool | None = None
    reason: str = Field(min_length=1)
    paired_cases: int = Field(default=0, ge=0)
    incumbent_pass_rate: Decimal | None = None
    candidate_pass_rate: Decimal | None = None
    #: Whether the gateway confirmed BOTH arms actually served traffic. False means the
    #: false-parity guard did not run: a harness whose cache we did not know to switch
    #: off returns two identical-looking arms while the candidate was never called.
    arms_verified: bool = False

    @property
    def blocks_recommendation(self) -> bool:
        """True unless the suite affirmatively cleared the candidate.

        Both a failure and a non-result block. With evals enabled, "we could not check
        your suite" is not grounds to switch a customer's model.
        """
        return self.passed is not True


class CustomerEvalRunResult(TenantScopedModel):
    """What came back from a dispatched job — a comparison, or a stated non-result."""

    job_id: str = Field(min_length=1)
    arms: tuple[EvalArmResult, ...] = ()
    not_evaluated: EvalNotEvaluatedReason | None = None

    @property
    def decided(self) -> bool:
        """Whether this run produced a comparison at all."""
        return self.not_evaluated is None

    @property
    def paired_case_ids(self) -> frozenset[str]:
        """Cases every arm ran — the only ones comparable across arms."""
        if not self.arms:
            return frozenset()
        paired = frozenset(case.case_id for case in self.arms[0].cases)
        for arm in self.arms[1:]:
            paired &= frozenset(case.case_id for case in arm.cases)
        return paired

    @property
    def label_source(self) -> LabelSource:
        """The suite's rung — the weakest rung among the cases actually compared."""
        return min(
            self._paired_rungs(),
            key=LABEL_SOURCE_STRENGTH.__getitem__,
            default=LabelSource.CUSTOMER_EVAL,
        )

    @property
    def confidence_distribution(self) -> Mapping[LabelSource, int]:
        """How many compared cases sat at each rung — the mix behind the headline rung."""
        counts: dict[LabelSource, int] = {}
        for rung in self._paired_rungs():
            counts[rung] = counts.get(rung, 0) + 1
        return counts

    def _paired_rungs(self) -> tuple[LabelSource, ...]:
        paired = self.paired_case_ids
        if not self.arms:
            return ()
        # One rung per compared case, taken from the first arm: a case's rung comes
        # from the assertions the suite declares, which are the suite's, not an arm's.
        return tuple(case.label_source for case in self.arms[0].cases if case.case_id in paired)

    @model_validator(mode="after")
    def _decides_or_says_why_not(self) -> CustomerEvalRunResult:
        if self.not_evaluated is not None:
            if self.arms:
                raise ValueError(
                    "a not_evaluated run must carry no arms; arms present would invite grading it"
                )
            return self
        if len(self.arms) < 2:
            raise ValueError("a decided run needs at least two arms, or a not_evaluated reason")
        variants = [arm.variant for arm in self.arms]
        if len(set(variants)) != len(variants):
            raise ValueError("arm variants must be distinct")
        if not self.paired_case_ids:
            raise ValueError(
                "no case ran on every arm, so nothing is comparable; "
                f"use not_evaluated={EvalNotEvaluatedReason.NO_PAIRED_CASES.value}"
            )
        return self
