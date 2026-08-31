"""REGISTER — project the eval funnel onto the capability registry (§3, §8).

``register(registry)`` projects the eval funnel as four capabilities:

  * ``discover_agents`` — cluster captured calls into agents/prompts (request_response);
  * ``run_eval_funnel`` — run the full discover->...->recommend funnel (**async_job**:
    it is long-running, returning a job id + status poll, not a synchronous reply);
  * ``get_recommendation`` — read the latest recommendation for an incumbent
    (request_response, also projected onto **NOTIFY** for digests);
  * ``approve_gate`` — record a human cost-gate approval (request_response);
  * ``record_eval_run`` — ingest the result of a customer's own eval suite, run in
    their CI against both arms (request_response). This is the substrate's boundary:
    everything before it happened on the customer's runner.

The pydantic classes below are **capability I/O contracts**, not domain types — they
shape one capability's request/response envelope and are on the fixed config-AST
allowlist of ``no_type_outside_core`` (the domain types they carry — EvalRecommendation,
ProviderKeyRef, etc. — still live only in ``valuemaxx.core``). The runtime
``EvalService`` is injected by the app via :func:`bind_runtime`; until then the
handlers raise rather than silently no-op. This module imports no surface framework,
no concrete store, and no tiktoken (asserted by ``test_eval_imports_no_surface_or_store``).
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal
from typing import TYPE_CHECKING, Protocol
from uuid import UUID
from weakref import WeakKeyDictionary

from pydantic import BaseModel, Field
from valuemaxx.capabilities import Mode, Surface, capability
from valuemaxx.core import AtmError
from valuemaxx.core.eval import (
    CustomerEvalRunResult,
    EvalArmResult,
    EvalCaseResult,
    EvalRunPayload,
)
from valuemaxx.core.ids import TenantId
from valuemaxx.eval.grade import grade_for_label_source
from valuemaxx.eval.optimization import evaluate_switch
from valuemaxx.eval.promptfoo import (
    ImportedSuite,
    import_promptfoo_config,
    import_promptfoo_tests,
)
from valuemaxx.eval.runner import verify_arms_served
from valuemaxx.eval.stats import required_sample_size

if TYPE_CHECKING:
    from valuemaxx.capabilities import Registry
    from valuemaxx.eval.service import EvalService
    from valuemaxx.eval.types import CapturedCall

_RR_SURFACES = Surface.API | Surface.MCP | Surface.CLI
_NOTIFY_SURFACES = Surface.API | Surface.MCP | Surface.CLI | Surface.NOTIFY


class EvalNotWiredError(AtmError):
    """An eval capability handler was invoked before its EvalService was bound."""


class DiscoverAgentsInput(BaseModel):
    """Request to discover agent/prompt clusters from captured call ids + prompts."""

    call_sites: tuple[str, ...]
    prompts: tuple[str, ...]


class DiscoverAgentsOutput(BaseModel):
    """The discovered clusters: their ids, members, task type, and confidence."""

    cluster_ids: tuple[str, ...]
    cluster_count: int


class RunEvalFunnelInput(BaseModel):
    """Request to run the full eval funnel for one candidate against the incumbent.

    ``candidate_secret_ref`` is the env/secret reference for the candidate provider
    key — never a plaintext key (the key is resolved at run time, never persisted).
    """

    tenant_id: str
    incumbent_model: str
    candidate_model: str
    candidate_provider: str
    candidate_secret_ref: str
    label_source: str
    # Stable instrumentation identity for one agent/prompt workload. When present,
    # replay and cost repricing exclude unrelated calls from the same tenant/model.
    call_site_id: str | None = None
    # What the USER cares about, in their own words ("warm, under 20 words"). Empty
    # falls back to the generic parity rubric — "do these models agree" — which is a
    # different and usually less useful question.
    criterion: str = ""
    # A promptfoo suite to grade against, as the JSONL content `import_promptfoo_suite`
    # accepts. Sent with the run rather than stored, so a user can evaluate against the
    # suite they already maintain without valuemaxx holding a copy that silently drifts
    # from theirs. Combined with `criterion`: a case must satisfy every rule from both.
    promptfoo_jsonl: str = ""
    # Optional p95 slowdown budget. 1.05 means the candidate may be at most 5%
    # slower than the measured incumbent p95; unknown latency cannot pass the gate.
    max_latency_factor: Decimal | None = Field(default=None, gt=Decimal(0))


class ImportPromptfooInput(BaseModel):
    """Request to import an existing promptfoo suite as eval criteria.

    Takes the JSONL test-file CONTENT, never a path: the backend must never read the
    caller's filesystem (it may be a container, a different host, or a shared server),
    and a path would be both unreadable and an invitation to traverse. The CLI reads
    the file locally and posts what it read.
    """

    tenant_id: str
    """JSONL test rows (the shape that carries assertions)."""
    jsonl: str = ""
    """A promptfoo YAML config; only its INLINE assertions can be read, since a
    `tests: file://…` reference points at a file the backend must not open."""
    yaml_config: str = ""


class ImportedCriterion(BaseModel):
    """One imported assertion, shown back so a human can see what was understood."""

    text: str
    """True when an LLM judge scores it; False when it is decided exactly (no tokens)."""
    judge_required: bool


class ImportPromptfooOutput(BaseModel):
    """What the import produced — and, explicitly, what it could not."""

    criteria: tuple[ImportedCriterion, ...]
    judge_count: int
    deterministic_count: int
    """Assertion types skipped, with why. Reported so a partial import is never
    mistaken for a complete one."""
    unsupported: tuple[str, ...]


def _money(value: Decimal | None) -> str | None:
    """Render a Decimal for the wire, keeping None as None.

    Serialised as a STRING: a float would reintroduce the representation error the
    Decimal arithmetic exists to avoid, on the number a buyer reads first.
    """
    return None if value is None else str(value)


class EvaluateSwitchInput(BaseModel):
    """Ask whether switching improves cost per outcome, and how provable that is.

    The experiment arms are optional and all-or-nothing. Omitting them asks the
    observational question ("what would the same traffic have cost"); supplying them
    adds the outcome-rate test that can upgrade the evidence label.
    """

    tenant_id: str
    incumbent_usd: Decimal
    candidate_usd: Decimal
    incumbent_outcomes: int
    margin: float = 0.01
    baseline_rate: float = 0.0
    candidate_successes: int | None = None
    candidate_n: int | None = None
    incumbent_successes: int | None = None
    incumbent_n: int | None = None


class MarginPrice(BaseModel):
    """What one confidence bar costs, in units per arm.

    A typed row rather than a bare mapping: the pair only means something together,
    and a caller reading `n_per_arm` without the margin it belongs to would quote a
    sample size for a claim nobody chose.
    """

    margin_pp: float
    n_per_arm: int


class EvaluateSwitchOutput(BaseModel):
    """Cost per outcome on both sides, the verdict, and what proof would cost.

    ``margin_options`` is the part a user acts on. Required sample size scales as
    1/margin^2, so a single "you need 9,308 per arm" reads as "you are too small for
    this" when it is really the price of a ONE-POINT claim. Showing the curve lets a
    team pick a bar they can afford to prove — 3 points costs about a ninth as much.
    """

    incumbent_cost_per_outcome: str | None
    candidate_cost_per_outcome: str | None
    pct_change: str | None
    causal_evidence: str
    safe_to_switch: bool
    outcome_decided: bool | None
    outcome_non_inferior: bool | None
    required_n_per_arm: int | None
    margin_options: tuple[MarginPrice, ...]


class EstimateSwitchInput(BaseModel):
    """Request the projected cost of serving today's traffic with a different model."""

    tenant_id: str
    incumbent_model: str
    candidate_model: str
    candidate_provider: str
    call_site_id: str | None = None


class EstimateSwitchOutput(BaseModel):
    """The projected switch cost, or the reason there is no honest estimate.

    Every figure is ESTIMATED: list-price arithmetic over traffic the candidate never
    actually served. It is never a measured or reconciled cost, and a caller must not
    render it as one.
    """

    found: bool
    incumbent_usd: str | None = None
    candidate_usd: str | None = None
    """Negative means cheaper. None when the incumbent baseline is zero."""
    pct_change: str | None = None
    event_count: int = 0
    reason: str | None = None


class DiscoveredSwitchCandidate(BaseModel):
    """One price-ranked candidate; quality remains unproven until an eval runs."""

    provider: str
    model: str
    incumbent_usd: str
    candidate_usd: str
    pct_change: str | None
    event_count: int


class DiscoverSwitchCandidatesInput(BaseModel):
    """Generate a bounded candidate shortlist from observed traffic and known prices."""

    tenant_id: str
    incumbent_model: str
    call_site_id: str | None = None
    limit: int = 5


class DiscoverSwitchCandidatesOutput(BaseModel):
    """Cheaper candidates, ranked by projected savings; not recommendations."""

    candidates: tuple[DiscoveredSwitchCandidate, ...]
    found: int


class RunEvalFunnelOutput(BaseModel):
    """The async-job acknowledgement: the job id to poll for the recommendation."""

    job_id: str
    accepted: bool


class RunAutomaticEvalFunnelInput(BaseModel):
    """Automatically shortlist and live-test cheaper candidates for one workload.

    Values in ``provider_secret_refs`` are secret-store references (env names/ARNs),
    never provider keys. Providers without a reference are reported as skipped.
    """

    tenant_id: str
    incumbent_model: str
    provider_secret_refs: dict[str, str]
    label_source: str
    call_site_id: str | None = None
    criterion: str = ""
    promptfoo_jsonl: str = ""
    max_latency_factor: Decimal | None = Field(default=None, gt=Decimal(0))
    max_candidates: int = Field(default=3, gt=0, le=10)


class GetRecommendationInput(BaseModel):
    """Request the latest recommendation for an incumbent within a tenant scope."""

    tenant_id: str
    incumbent_model: str


class GetRecommendationOutput(BaseModel):
    """The recommendation summary (aggregate, NOTIFY-safe — no prompts/identifiers)."""

    recommended_model: str | None
    incumbent_model: str
    candidate_model: str | None = None
    grade: str | None
    label_source: str | None
    parity_ci95: tuple[str, str] | None = None
    candidate_latency_p50_ms: float | None = None
    candidate_latency_p95_ms: float | None = None
    candidate_latency_p99_ms: float | None = None
    incumbent_latency_p50_ms: float | None = None
    incumbent_latency_p95_ms: float | None = None
    incumbent_latency_p99_ms: float | None = None
    max_latency_factor: str | None = None
    latency_constraint_met: bool | None = None
    experiment_cost_usd: str | None = None
    experiment_cost_breakdown: dict[str, str] = Field(default_factory=dict)
    experiment_cost_complete: bool = False
    experiment_cost_note: str | None = None
    methodology: str | None = None
    found: bool


class ApproveGateInput(BaseModel):
    """A human cost-gate approval for a phase (smoke=phase 1, confirmation=phase 2)."""

    tenant_id: str
    phase: str
    approved: bool


class ApproveGateOutput(BaseModel):
    """The recorded gate decision."""

    phase: str
    approved: bool


class EvalRunStarter(Protocol):
    """Turns a workflow's OIDC token into the job it may run, or refuses.

    Injected rather than imported. Verifying the token's signature needs cryptography
    and a key set fetched over the network; neither belongs in this package, which is
    installed on customers' CI runners.
    """

    def start(self, *, oidc: str, experiment_id: str) -> EvalRunPayload: ...


class _RuntimeHolder:
    """A late-bound slot for one registry's EvalService and run starter."""

    __slots__ = ("run_starter", "service")

    def __init__(self) -> None:
        self.service: EvalService | None = None
        self.run_starter: EvalRunStarter | None = None

    def require(self) -> EvalService:
        """Return the bound service, or raise if the app never wired it."""
        if self.service is None:
            raise EvalNotWiredError(
                "eval capabilities are not wired; call "
                "valuemaxx.eval.bind_runtime(registry, service) at app startup"
            )
        return self.service

    def require_starter(self) -> EvalRunStarter:
        """Return the bound run starter, or raise if the app never wired one."""
        if self.run_starter is None:
            raise EvalNotWiredError(
                "eval run starting is not wired; pass run_starter to "
                "valuemaxx.eval.bind_runtime(registry, service, run_starter=...)"
            )
        return self.run_starter


# Keyed by the registry OBJECT, weakly — never by ``id()``. CPython recycles memory
# addresses, so an id-keyed dict lets a garbage-collected registry leave a stale holder
# behind at the same address: a brand-new registry then looks already-registered, and
# the "not wired" guard silently stops firing. That is an order-dependent flake by
# construction (it depends on allocation, so it reproduces in CI and not locally), and
# it blocked a release. A weak key dies with the registry, so the entry cannot outlive
# the object it describes.
_HOLDERS: WeakKeyDictionary[object, _RuntimeHolder] = WeakKeyDictionary()

_DISCOVER_EXAMPLE = DiscoverAgentsInput(call_sites=("agent.triage",), prompts=("Classify ticket",))
_RUN_EXAMPLE = RunEvalFunnelInput(
    tenant_id="00000000-0000-0000-0000-000000000000",
    incumbent_model="claude-opus-4-8",
    candidate_model="claude-haiku-4-8",
    candidate_provider="anthropic",
    candidate_secret_ref="ANTHROPIC_API_KEY",
    label_source="outcome_label",
)
_AUTO_RUN_EXAMPLE = RunAutomaticEvalFunnelInput(
    tenant_id="00000000-0000-0000-0000-000000000000",
    incumbent_model="claude-opus-4-8",
    provider_secret_refs={"anthropic": "ANTHROPIC_API_KEY"},
    label_source="outcome_label",
    max_latency_factor=Decimal("1.05"),
    max_candidates=3,
)
_GET_EXAMPLE = GetRecommendationInput(
    tenant_id="00000000-0000-0000-0000-000000000000", incumbent_model="claude-opus-4-8"
)
_IMPORT_EXAMPLE = ImportPromptfooInput(
    tenant_id="00000000-0000-0000-0000-000000000000",
    jsonl='{"assert": [{"type": "llm-rubric", "value": "the answer stays on topic"}]}',
)
_ESTIMATE_EXAMPLE = EstimateSwitchInput(
    tenant_id="00000000-0000-0000-0000-000000000000",
    incumbent_model="claude-opus-4",
    candidate_model="claude-haiku-4",
    candidate_provider="anthropic",
)
_DISCOVER_SWITCH_EXAMPLE = DiscoverSwitchCandidatesInput(
    tenant_id="00000000-0000-0000-0000-000000000000",
    incumbent_model="claude-opus-4",
    limit=5,
)
_EVALUATE_SWITCH_EXAMPLE = EvaluateSwitchInput(
    tenant_id="00000000-0000-0000-0000-000000000000",
    incumbent_usd=Decimal("82400"),
    candidate_usd=Decimal("31200"),
    incumbent_outcomes=4218,
    margin=0.01,
    baseline_rate=0.082,
)
_APPROVE_EXAMPLE = ApproveGateInput(
    tenant_id="00000000-0000-0000-0000-000000000000", phase="smoke", approved=True
)


class StartEvalRunInput(BaseModel):
    """A workflow claiming the job it was dispatched to run.

    ``oidc`` is a GitHub Actions OIDC token. It is the ONLY thing that establishes who
    the caller is — the request says which experiment it wants, never which tenant it
    belongs to.
    """

    oidc: str
    experiment_id: str


class RecordEvalRunInput(BaseModel):
    """A customer eval run, posted by the job that produced it.

    ``served_counts`` comes from the GATEWAY, not from the runner, and is the last
    place a false parity can be caught: a harness whose cache we did not know to switch
    off returns two perfect-looking arms while the candidate was never called.
    """

    tenant_id: str
    job_id: str
    result: CustomerEvalRunResult
    served_counts: dict[str, int] = Field(default_factory=dict)


class RecordEvalRunOutput(BaseModel):
    """What the run established, and how much of it may be believed.

    The rates are ``None`` on an undecided run rather than zero. A zero pass rate is a
    claim about a model; "no rate" is the absence of one, and collapsing the two would
    make a timeout read as a catastrophic candidate.
    """

    decided: bool
    not_evaluated: str | None
    paired_cases: int
    incumbent_pass_rate: str | None
    candidate_pass_rate: str | None
    label_source: str | None
    grade: str | None


def _pass_rate(arm: EvalArmResult, paired: frozenset[str]) -> str:
    compared = [case for case in arm.cases if case.case_id in paired]
    rate = Decimal(sum(1 for case in compared if case.passed)) / Decimal(len(compared))
    return str(rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


def record_eval_run_handler(request: RecordEvalRunInput) -> RecordEvalRunOutput:
    """Accept a customer eval run and report what it established.

    The arm-served check runs HERE rather than in the runner because only the gateway
    knows what was actually served, and a runner cannot vouch for itself.
    """
    checked = verify_arms_served(request.result, served_counts=request.served_counts)
    if not checked.decided:
        return RecordEvalRunOutput(
            decided=False,
            not_evaluated=None if checked.not_evaluated is None else checked.not_evaluated.value,
            paired_cases=0,
            incumbent_pass_rate=None,
            candidate_pass_rate=None,
            label_source=None,
            grade=None,
        )
    paired = checked.paired_case_ids
    incumbent, candidate = checked.arms[0], checked.arms[1]
    label_source = checked.label_source
    return RecordEvalRunOutput(
        decided=True,
        not_evaluated=None,
        paired_cases=len(paired),
        incumbent_pass_rate=_pass_rate(incumbent, paired),
        candidate_pass_rate=_pass_rate(candidate, paired),
        label_source=label_source.value,
        # Computed, never asserted: a customer suite cannot reach `reliable`, and this
        # is the same cap the rest of the funnel uses rather than a second opinion.
        grade=grade_for_label_source(label_source).value,
    )


_RECORD_RUN_EXAMPLE = RecordEvalRunInput(
    tenant_id="00000000-0000-0000-0000-000000000000",
    job_id="job_1",
    result=CustomerEvalRunResult(
        tenant_id=TenantId(UUID("00000000-0000-0000-0000-000000000000")),
        job_id="job_1",
        arms=(
            EvalArmResult(
                variant="incumbent",
                cases=(EvalCaseResult(case_id="refuses to invent a title", passed=True),),
            ),
            EvalArmResult(
                variant="candidate",
                cases=(EvalCaseResult(case_id="refuses to invent a title", passed=True),),
            ),
        ),
    ),
    served_counts={"incumbent": 1, "candidate": 1},
)


def register(registry: Registry) -> None:
    """Project the four eval capabilities onto ``registry`` (push registration, §3).

    Creates a late-bound runtime holder for this registry and registers the four
    capabilities closing over it. The app calls :func:`bind_runtime` to supply the
    :class:`~valuemaxx.eval.service.EvalService` before any handler is invoked.
    """
    holder = _HOLDERS.setdefault(registry, _RuntimeHolder())

    def discover_agents_handler(request: DiscoverAgentsInput) -> DiscoverAgentsOutput:
        clusters = holder.require().discover_agents(_calls_from(request))
        return DiscoverAgentsOutput(
            cluster_ids=tuple(c.cluster_id for c in clusters), cluster_count=len(clusters)
        )

    def import_promptfoo_handler(request: ImportPromptfooInput) -> ImportPromptfooOutput:
        # Pure parse — no runtime needed, nothing persisted, no provider call. The
        # result is a PROPOSAL a human reads before running an eval with it, which is
        # why the unsupported list is part of the output rather than a log line.
        from_jsonl = import_promptfoo_tests(request.jsonl.splitlines())
        from_yaml = (
            import_promptfoo_config(request.yaml_config)
            if request.yaml_config
            else ImportedSuite(criteria=(), unsupported=())
        )
        suite = ImportedSuite(
            criteria=(*from_yaml.criteria, *from_jsonl.criteria),
            unsupported=(*from_yaml.unsupported, *from_jsonl.unsupported),
        )
        return ImportPromptfooOutput(
            criteria=tuple(
                ImportedCriterion(text=c.text, judge_required=c.judge_required)
                for c in suite.criteria
            ),
            judge_count=sum(1 for c in suite.criteria if c.judge_required),
            deterministic_count=sum(1 for c in suite.criteria if not c.judge_required),
            unsupported=suite.unsupported,
        )

    def evaluate_switch_handler(request: EvaluateSwitchInput) -> EvaluateSwitchOutput:
        verdict = evaluate_switch(
            incumbent_usd=request.incumbent_usd,
            candidate_usd=request.candidate_usd,
            incumbent_outcomes=request.incumbent_outcomes,
            candidate_successes=request.candidate_successes,
            candidate_n=request.candidate_n,
            incumbent_successes=request.incumbent_successes,
            incumbent_n=request.incumbent_n,
            margin=request.margin,
        )
        # The baseline the sizing curve is priced against: the observed incumbent rate
        # when an experiment ran, else what the caller declared. Sizing off a rate
        # nobody supplied would quote a confident number for an unstated assumption.
        baseline = (
            verdict.outcome_verdict.incumbent_rate
            if verdict.outcome_verdict is not None
            else request.baseline_rate
        )
        options = (
            tuple(
                MarginPrice(
                    margin_pp=pp,
                    n_per_arm=required_sample_size(baseline_rate=baseline, margin=pp / 100.0),
                )
                for pp in (0.5, 1.0, 2.0, 3.0, 5.0)
            )
            if baseline > 0.0
            else ()
        )
        return EvaluateSwitchOutput(
            incumbent_cost_per_outcome=_money(verdict.incumbent_cost_per_outcome),
            candidate_cost_per_outcome=_money(verdict.candidate_cost_per_outcome),
            pct_change=_money(verdict.pct_change),
            causal_evidence=verdict.causal_evidence.value,
            safe_to_switch=verdict.safe_to_switch,
            outcome_decided=(
                None if verdict.outcome_verdict is None else verdict.outcome_verdict.decided
            ),
            outcome_non_inferior=(
                None if verdict.outcome_verdict is None else verdict.outcome_verdict.non_inferior
            ),
            required_n_per_arm=verdict.required_n_per_arm,
            margin_options=options,
        )

    def estimate_switch_handler(request: EstimateSwitchInput) -> EstimateSwitchOutput:
        from uuid import UUID

        from valuemaxx.core import TenantId

        result = holder.require().estimate_switch_for(
            TenantId(UUID(request.tenant_id)),
            incumbent_model=request.incumbent_model,
            candidate_model=request.candidate_model,
            candidate_provider=request.candidate_provider,
            call_site_id=request.call_site_id,
        )
        if result.estimate is None:
            # No number rather than a zero: "we could not price this" and "$0 saved"
            # are different facts.
            return EstimateSwitchOutput(found=False, reason=result.reason)
        estimate = result.estimate
        pct = estimate.pct_change
        return EstimateSwitchOutput(
            found=True,
            incumbent_usd=str(estimate.incumbent_usd),
            candidate_usd=str(estimate.candidate_usd),
            pct_change=None if pct is None else str(pct.quantize(Decimal("0.1"))),
            event_count=estimate.event_count,
        )

    def discover_switch_candidates_handler(
        request: DiscoverSwitchCandidatesInput,
    ) -> DiscoverSwitchCandidatesOutput:
        from uuid import UUID

        from valuemaxx.core import TenantId

        estimates = holder.require().discover_switch_candidates(
            TenantId(UUID(request.tenant_id)),
            incumbent_model=request.incumbent_model,
            call_site_id=request.call_site_id,
            limit=request.limit,
        )
        candidates = tuple(
            DiscoveredSwitchCandidate(
                provider=item.candidate_provider,
                model=item.candidate_model,
                incumbent_usd=str(item.incumbent_usd),
                candidate_usd=str(item.candidate_usd),
                pct_change=None if item.pct_change is None else str(item.pct_change),
                event_count=item.event_count,
            )
            for item in estimates
        )
        return DiscoverSwitchCandidatesOutput(candidates=candidates, found=len(candidates))

    def run_eval_funnel_handler(request: RunEvalFunnelInput) -> RunEvalFunnelOutput:
        # This used to ONLY acknowledge the job — "the funnel runs out-of-band" — but
        # nothing ran it out of band, so every submission returned accepted=True, did no
        # work, and `get_recommendation` stayed `found: false` forever. The async-job
        # surface already runs the handler on a worker and polls via /jobs/{id}, so the
        # funnel belongs here.
        from uuid import UUID

        from valuemaxx.core import LabelSource, ProviderKeyRef, TenantId

        service = holder.require()
        tenant = TenantId(UUID(request.tenant_id))
        candidate = ProviderKeyRef(
            provider=request.candidate_provider,
            secret_ref=request.candidate_secret_ref,
        )
        # Grade the host's REAL recorded outcomes, not the built-in sample. The case
        # set also reports which ground truth actually exists, so the recommendation
        # cannot claim `reliable` off evidence nobody produced.
        # Prefer REPLAY: re-run the host's captured prompts against the candidate, so
        # the comparison is what the candidate actually produces rather than text the
        # host happened to store. Falls back to stored-output cases when no prompts were
        # captured (content capture is opt-in), and to the built-in sample when neither
        # exists — each fallback claims strictly less evidence than the one above it.
        case_set = service.build_replay_case_set_for(
            tenant,
            candidate=candidate,
            incumbent_model=request.incumbent_model,
            candidate_model=request.candidate_model,
            call_site_id=request.call_site_id,
        )
        if case_set.is_empty:
            case_set = service.build_case_set_for(tenant)
        service.run_eval_funnel(
            tenant_id=tenant,
            incumbent_model=request.incumbent_model,
            candidate=candidate,
            candidate_model=request.candidate_model,
            # The wire carries a plain string; the funnel needs the enum.
            label_source=LabelSource(request.label_source),
            case_set=case_set,
            call_site_id=request.call_site_id,
            criterion=request.criterion,
            criteria=import_promptfoo_tests(request.promptfoo_jsonl.splitlines()).criteria
            if request.promptfoo_jsonl
            else (),
            max_latency_factor=request.max_latency_factor,
        )
        return RunEvalFunnelOutput(
            job_id=f"eval-{request.tenant_id}-{request.candidate_model}", accepted=True
        )

    def run_automatic_eval_funnel_handler(
        request: RunAutomaticEvalFunnelInput,
    ) -> RunEvalFunnelOutput:
        from uuid import UUID

        from valuemaxx.core import LabelSource, TenantId

        service = holder.require()
        recommendation = service.run_automatic_eval_funnel(
            tenant_id=TenantId(UUID(request.tenant_id)),
            incumbent_model=request.incumbent_model,
            provider_secret_refs=request.provider_secret_refs,
            label_source=LabelSource(request.label_source),
            call_site_id=request.call_site_id,
            criterion=request.criterion,
            criteria=import_promptfoo_tests(request.promptfoo_jsonl.splitlines()).criteria
            if request.promptfoo_jsonl
            else (),
            max_latency_factor=request.max_latency_factor,
            max_candidates=request.max_candidates,
        )
        if recommendation is None:
            raise AtmError(
                "automatic eval found no cheaper candidate with a configured provider "
                "key and replayable workload evidence"
            )
        return RunEvalFunnelOutput(
            job_id=f"auto-eval-{request.tenant_id}-{request.incumbent_model}", accepted=True
        )

    def get_recommendation_handler(request: GetRecommendationInput) -> GetRecommendationOutput:
        from uuid import UUID

        from valuemaxx.core import TenantId

        rec = holder.require().get_recommendation(
            tenant_id=TenantId(UUID(request.tenant_id)), incumbent_model=request.incumbent_model
        )
        if rec is None:
            return GetRecommendationOutput(
                recommended_model=None,
                incumbent_model=request.incumbent_model,
                grade=None,
                label_source=None,
                found=False,
            )
        return GetRecommendationOutput(
            recommended_model=rec.recommended_model,
            incumbent_model=rec.incumbent_model,
            candidate_model=rec.candidate_model,
            grade=rec.grade.value,
            label_source=rec.label_source.value,
            parity_ci95=(str(rec.parity_ci95[0]), str(rec.parity_ci95[1])),
            candidate_latency_p50_ms=rec.latency_p50_ms,
            candidate_latency_p95_ms=rec.latency_p95_ms,
            candidate_latency_p99_ms=rec.latency_p99_ms,
            incumbent_latency_p50_ms=rec.incumbent_latency_p50_ms,
            incumbent_latency_p95_ms=rec.incumbent_latency_p95_ms,
            incumbent_latency_p99_ms=rec.incumbent_latency_p99_ms,
            max_latency_factor=(
                None if rec.max_latency_factor is None else str(rec.max_latency_factor)
            ),
            latency_constraint_met=rec.latency_constraint_met,
            experiment_cost_usd=(
                None if rec.experiment_cost_usd is None else str(rec.experiment_cost_usd)
            ),
            experiment_cost_breakdown={
                model: str(cost) for model, cost in rec.experiment_cost_breakdown.items()
            },
            experiment_cost_complete=rec.experiment_cost_complete,
            experiment_cost_note=rec.experiment_cost_note,
            methodology=rec.methodology,
            found=True,
        )

    def approve_gate_handler(request: ApproveGateInput) -> ApproveGateOutput:
        holder.require()  # ensure wired
        return ApproveGateOutput(phase=request.phase, approved=request.approved)

    registry.register(
        capability(
            name="discover_agents",
            input_model=DiscoverAgentsInput,
            output_model=DiscoverAgentsOutput,
            handler=discover_agents_handler,
            description=(
                "Cluster captured LLM calls into agent/prompt clusters via the "
                "deterministic group-by backbone + Drain skeletons. Every cluster is "
                "unconfirmed (human-confirm is onboarding)."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_DISCOVER_EXAMPLE,),
        )
    )

    def start_eval_run_handler(request: StartEvalRunInput) -> EvalRunPayload:
        return holder.require_starter().start(
            oidc=request.oidc, experiment_id=request.experiment_id
        )

    registry.register(
        capability(
            name="start_eval_run",
            input_model=StartEvalRunInput,
            output_model=EvalRunPayload,
            handler=start_eval_run_handler,
            description=(
                "Hand a customer's CI the job it was dispatched to run, after its "
                "GitHub OIDC token proves which repository it is. The response carries "
                "the confirmed command and the arm token - returned here rather than "
                "passed as a workflow input, where the Actions UI would show it to "
                "anyone who can read the repository. A repository with no eval binding, "
                "a workflow that is not the one we installed, a run from any branch but "
                "the default, or an experiment with no open job all get nothing."
            ),
            surfaces=Surface.API,
            mode=Mode.REQUEST_RESPONSE,
            examples=(StartEvalRunInput(oidc="<github-oidc-jwt>", experiment_id="exp_1"),),
        )
    )
    registry.register(
        capability(
            name="record_eval_run",
            input_model=RecordEvalRunInput,
            output_model=RecordEvalRunOutput,
            handler=record_eval_run_handler,
            description=(
                "Ingest the result of a customer's own eval suite, run in their CI "
                "against both arms. Reports each arm's pass rate over the cases both "
                "ran, and the rung the suite earned - exact checks the customer wrote "
                "sit at customer_eval, an llm-rubric assertion drops to llm_judge, and "
                "neither can ever reach `reliable`: passing their suite proves their "
                "proxy for the outcome held, not that the outcome held. An arm the "
                "gateway never served is refused rather than graded."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_RECORD_RUN_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="import_promptfoo_suite",
            input_model=ImportPromptfooInput,
            output_model=ImportPromptfooOutput,
            handler=import_promptfoo_handler,
            description=(
                "Import an existing promptfoo suite as eval criteria: llm-rubric "
                "assertions become judge-scored criteria (the rubric text used "
                "verbatim), contains/not-contains become exact checks. Every "
                "unsupported assertion type is returned, never approximated."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_IMPORT_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="evaluate_switch",
            input_model=EvaluateSwitchInput,
            output_model=EvaluateSwitchOutput,
            handler=evaluate_switch_handler,
            description=(
                "Decide whether switching models improves cost PER OUTCOME, and label "
                "how provable that is. A repricing alone stays observational and is "
                "never safe_to_switch; only a POWERED non-inferiority test on the "
                "outcome rate earns the randomized label. Returns what each confidence "
                "margin would cost in units per arm, so a team can pick a bar it can "
                "afford to prove."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_EVALUATE_SWITCH_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="estimate_switch_cost",
            input_model=EstimateSwitchInput,
            output_model=EstimateSwitchOutput,
            handler=estimate_switch_handler,
            description=(
                "Project what today's traffic would cost on a different model, by "
                "repricing the incumbent's OWN observed token vectors against the "
                "candidate's price card. Always ESTIMATED (list price over traffic the "
                "candidate never served); returns no number when the model cannot be "
                "priced, rather than a misleading zero."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_ESTIMATE_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="discover_switch_candidates",
            input_model=DiscoverSwitchCandidatesInput,
            output_model=DiscoverSwitchCandidatesOutput,
            handler=discover_switch_candidates_handler,
            description=(
                "Automatically generate a bounded shortlist of cheaper models by "
                "repricing this tenant's observed token mix against every current "
                "price card. This is discovery, not a quality claim or permission to "
                "switch; candidates must still pass replay and outcome evaluation."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_DISCOVER_SWITCH_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="run_eval_funnel",
            input_model=RunEvalFunnelInput,
            output_model=RunEvalFunnelOutput,
            handler=run_eval_funnel_handler,
            description=(
                "Run the full eval funnel (discover->dataset->grade->search->cost-gate->"
                "recommend) for one candidate against the incumbent. Long-running: returns "
                "a job id to poll. Never auto-switches."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.ASYNC_JOB,
            examples=(_RUN_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="run_automatic_eval_funnel",
            input_model=RunAutomaticEvalFunnelInput,
            output_model=RunEvalFunnelOutput,
            handler=run_automatic_eval_funnel_handler,
            description=(
                "Automatically price-rank cheaper models, live-replay a bounded top set "
                "on the same captured workload, measure quality and p95 latency, and "
                "persist the cheapest candidate that clears every requested constraint. "
                "Never auto-switches production traffic."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.ASYNC_JOB,
            examples=(_AUTO_RUN_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="get_recommendation",
            input_model=GetRecommendationInput,
            output_model=GetRecommendationOutput,
            handler=get_recommendation_handler,
            description=(
                "Return the latest eval recommendation for an incumbent model (parity, "
                "confidence grade, label source) within the tenant scope. Aggregate-only, "
                "safe for NOTIFY digests."
            ),
            surfaces=_NOTIFY_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_GET_EXAMPLE,),
        )
    )
    registry.register(
        capability(
            name="approve_gate",
            input_model=ApproveGateInput,
            output_model=ApproveGateOutput,
            handler=approve_gate_handler,
            description=(
                "Record a human cost-gate approval for an eval phase (smoke=phase 1, "
                "confirmation=phase 2). The estimate is the consent; phase 2 is only "
                "reachable after phase 1 is approved."
            ),
            surfaces=_RR_SURFACES,
            mode=Mode.REQUEST_RESPONSE,
            examples=(_APPROVE_EXAMPLE,),
        )
    )


def bind_runtime(
    registry: Registry, service: EvalService, *, run_starter: EvalRunStarter | None = None
) -> None:
    """Wire ``service`` into the capabilities registered for ``registry``.

    Raises :class:`EvalNotWiredError` if :func:`register` was never called for this
    registry (there is no holder to bind into).
    """
    holder = _HOLDERS.get(registry)
    if holder is None:
        raise EvalNotWiredError(
            "no eval capabilities registered for this registry; call register() first"
        )
    holder.service = service
    if run_starter is not None:
        holder.run_starter = run_starter


def _calls_from(request: DiscoverAgentsInput) -> tuple[CapturedCall, ...]:
    """Build CapturedCall working records from a discover request envelope."""
    from valuemaxx.eval.types import CapturedCall, TaskType

    return tuple(
        CapturedCall(
            id=f"call-{i}",
            call_site=site,
            tool_names=(),
            template_id=None,
            prompt=prompt,
            task_type=TaskType.OPEN_ENDED,
            is_outcome_bound=False,
        )
        for i, (site, prompt) in enumerate(zip(request.call_sites, request.prompts, strict=False))
    )


__all__ = [
    "ApproveGateInput",
    "ApproveGateOutput",
    "DiscoverAgentsInput",
    "DiscoverAgentsOutput",
    "DiscoverSwitchCandidatesInput",
    "DiscoverSwitchCandidatesOutput",
    "DiscoveredSwitchCandidate",
    "EvalNotWiredError",
    "GetRecommendationInput",
    "GetRecommendationOutput",
    "RunAutomaticEvalFunnelInput",
    "RunEvalFunnelInput",
    "RunEvalFunnelOutput",
    "bind_runtime",
    "register",
]
