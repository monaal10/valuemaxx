"""SERVICE — EvalService orchestrates the funnel over injected deps + repo ABCs.

``EvalService`` wires the eval funnel's stages (discover -> dataset -> grade ->
search -> cost-gate -> report -> cadence) over **injected** dependencies: the
reconstructibility validator, the LLM judge, the provider tokenizer, an optional
embedder, and the two repository ABCs. It holds **no module-global state** and never
imports a concrete store / surface framework / sibling logic package — everything is
constructor-injected, so the whole funnel is deterministic and testable with fakes.

This is the logic seam the capabilities (``capabilities.py``) project onto the
registry; it carries no surface knowledge of its own.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Final

from valuemaxx.core import AtmError, BindingTier, EvalGrade, LabelSource, SignalClass
from valuemaxx.domain import EvalCandidateDisposition, EvalCandidateTrial, ProviderKeyRef
from valuemaxx.domain.eval import EvalArtifact
from valuemaxx.eval.cases import CaseSet, build_case_set
from valuemaxx.eval.costgate import (
    Phase1Approval,
    estimate_full_run_cost,
    estimate_smoke_cost,
)
from valuemaxx.eval.criteria import EvalCriterion, compile_criteria, compile_criterion
from valuemaxx.eval.discover import discover_clusters
from valuemaxx.eval.errors import EvalNotWiredError
from valuemaxx.eval.grade import CaseGrade, GradeInputs, grade_case
from valuemaxx.eval.replay import (
    DEFAULT_REPLAY_CASES,
    build_replay_case_set,
    parse_samples,
)
from valuemaxx.eval.report import RecommendationInputs, build_recommendation
from valuemaxx.eval.runner import arm_base_url, cache_disabling_env, managed_key_env
from valuemaxx.eval.sandbox import (
    ExperimentPolicyPublisher,
    SandboxClient,
    SandboxLauncher,
)
from valuemaxx.eval.savings import (
    SwitchEstimate,
    SwitchEstimateResult,
    discover_switches,
    estimate_switch,
)
from valuemaxx.eval.stats import Percentiles, percentiles
from valuemaxx.eval.types import TaskType

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from valuemaxx.core import Embedder, LlmJudge, TenantId
    from valuemaxx.core.pricing import PriceBook, PriceCard
    from valuemaxx.core.repositories import CostEventRepository, RawRecordRepository
    from valuemaxx.domain import CostEstimate, EvalRecommendation
    from valuemaxx.domain.eval import EvalArtifactRepository, EvalBundleManifest
    from valuemaxx.domain.eval.repositories import (
        EvalDatasetRepository,
        EvalRecommendationRepository,
        EvalRepoBindingRepository,
    )
    from valuemaxx.domain.repositories import OutcomeEventRepository
    from valuemaxx.eval.bundle_load import BundleLoader
    from valuemaxx.eval.costgate import ProviderTokenizer
    from valuemaxx.eval.replay import CandidateRunnerFactory
    from valuemaxx.eval.savings import CostPricer
from valuemaxx.eval.types import (
    CapturedCall,
    ClusterCandidate,
    ReconstructibilityValidator,
)

# The variant a build-time check addresses. One arm, patching nothing: a check asks
# whether the suite runs here at all, not whether a candidate holds up.
_CHECK_VARIANT: Final[str] = "incumbent"

# Appended when the check ran with no credential attached. Without it a customer reads
# "your suite exited 1" and goes looking at their suite, when the real answer is that
# nobody has saved a provider key yet.
_NO_KEY_HINT: Final[str] = (
    ". No provider key was attached to this run, so an authentication failure here is "
    "expected — save a key for this provider and check again"
)


@dataclass(frozen=True, slots=True)
class _CheckOutcome:
    """Whether the check ran and what it found. ``passed=None`` means we could not tell."""

    passed: bool | None
    detail: str


@dataclass(frozen=True, slots=True)
class UploadedBundle:
    """A loaded suite, and what happened when we tried to run it.

    ``checked=False`` means we did not try. ``check_passed=None`` means we tried and
    could not tell — a different fact from a pass, and the one that must never be
    reported as readiness.
    """

    artifact: EvalArtifact
    checked: bool
    check_passed: bool | None = None
    check_detail: str = ""


@dataclass(frozen=True, slots=True)
class EvalService:
    """Orchestrates the eval funnel over injected deps and repository ABCs (no globals).

    All dependencies are constructor-injected: the two repos (tenant-scoped
    persistence), the reconstructibility validator (the §8.2 honesty seam), the LLM
    judge, the provider tokenizer (exact token counts), and an optional embedder.
    Two services share nothing, so runs are isolated and deterministic.
    """

    dataset_repo: EvalDatasetRepository
    recommendation_repo: EvalRecommendationRepository
    validator: ReconstructibilityValidator
    judge: LlmJudge
    provider: ProviderTokenizer
    embedder: Embedder | None = None
    # Optional so the pure service stays constructible without a store. When present,
    # the funnel grades the host's REAL recorded outcomes instead of the built-in
    # sample — a recommendation computed from fabricated cases says nothing about
    # their workload, and would say it confidently.
    # Where a confirmed eval suite is written. Optional so the pure service stays
    # constructible without a store; absent, `confirm_eval_suite` refuses rather than
    # accepting a confirmation it would silently drop.
    repo_binding_repo: EvalRepoBindingRepository | None = None
    outcome_repo: OutcomeEventRepository | None = None
    # The replay corpus: captured prompts + the incumbent's real responses. With it the
    # funnel RE-RUNS those prompts against the candidate instead of comparing text the
    # host happened to store, which is the difference between evaluating a model and
    # comparing fixtures.
    raw_record_repo: RawRecordRepository | None = None
    # Cost traffic + pricing, for "what would switching save". Optional so the pure
    # service stays constructible; without them a switch estimate reports why it cannot
    # be made rather than returning a zero.
    cost_repo: CostEventRepository | None = None
    pricebook: PriceBook | None = None
    price: CostPricer | None = None
    candidate_runner_factory: CandidateRunnerFactory | None = None
    # Loads an uploaded suite into its sandbox. Optional so the pure service stays
    # constructible without one; absent, an upload refuses rather than silently
    # accepting a suite it has nowhere to put.
    bundle_loader: BundleLoader | None = None
    # Runs a loaded suite once, to check it can run at all. Separate from the loader
    # because loading and running are different permissions and different failures.
    sandbox_client: SandboxClient | None = None
    gateway_url: str = ""
    # Publishes the check's arm to the gateway for the length of one run. Without it a
    # check runs with no credential attached and can only ever report an authentication
    # failure — which would tell every customer their working suite is broken.
    check_policies: ExperimentPolicyPublisher | None = None
    # The tenant's own key for a provider, resolved from the sealed store. The sandbox
    # never holds it; the gateway attaches it to the check's arm.
    resolve_provider_key: Callable[[TenantId, str], str | None] | None = None
    # Where a loaded artifact is recorded. Optional so the pure service stays
    # constructible; absent, an upload still loads and checks but nothing can find the
    # suite afterwards, so the control loop would never see it.
    artifact_repo: EvalArtifactRepository | None = None

    def upload_eval_bundle(
        self,
        manifest: EvalBundleManifest,
        contents: Mapping[str, bytes],
        *,
        install_command: Sequence[str] = (),
        check: bool = True,
    ) -> UploadedBundle:
        """Load an uploaded suite into its sandbox, freeze it, and optionally run it once.

        The check is the point of the command, not a flourish. A suite that works on a
        laptop very often will not work under ``gateway_only``, because on a laptop
        everything is reachable — the install it does at run time, the fixture it fetches,
        the internal API it calls. Without a check those surface during the first
        unattended experiment, in a sandbox that no longer exists, as a non-result the
        customer cannot debug. Running once here moves that failure in front of the
        person who can fix it.

        A failed check does NOT discard the artifact. The suite is loaded and pinned
        either way; what the check decides is whether we tell the customer it is ready.
        Throwing away a correctly-loaded suite because its first run failed would make
        every fix a full re-upload.

        Raises:
            EvalError: no loader is configured, so there is nowhere to put the suite.
        """
        if self.bundle_loader is None:
            raise EvalNotWiredError(
                "no bundle loader is configured in this deployment; refusing an upload "
                "we have nowhere to put"
            )

        sprite, checkpoint = self.bundle_loader.load_bundle(
            manifest, contents, install_command=install_command or None
        )
        artifact = EvalArtifact(
            tenant_id=manifest.tenant_id,
            call_site_id=manifest.call_site_id,
            sprite=sprite,
            checkpoint=checkpoint,
            egress=manifest.egress,
            allowed_hosts=manifest.allowed_hosts,
            spec=manifest.spec,
            built_at=datetime.now(UTC),
        )
        # Persisted BEFORE the check runs. The suite is loaded and the checkpoint is
        # pinned by this point, and those are facts whether or not it runs cleanly —
        # losing the record because a first run failed would strand a real sprite that
        # nothing references and make every fix a full re-upload.
        if self.artifact_repo is not None:
            self.artifact_repo.upsert(manifest.tenant_id, artifact)

        if not check:
            return UploadedBundle(artifact=artifact, checked=False)
        outcome = self._check_run(artifact)
        return UploadedBundle(
            artifact=artifact,
            checked=True,
            check_passed=outcome.passed,
            check_detail=outcome.detail,
        )

    def _check_run(self, artifact: EvalArtifact) -> _CheckOutcome:
        """Run the loaded suite once under the real policy and report what happened."""
        if self.sandbox_client is None or not self.gateway_url:
            # Honest non-answer rather than a pass. "We could not check" and "it passed"
            # are different facts, and only one of them means the suite is ready.
            return _CheckOutcome(
                None, "no sandbox client or gateway configured, so nothing was run"
            )

        # A fresh, unguessable token per check. The arm address used to be the literal
        # `/x/check/...`, which was harmless while nothing rode on it — but the gateway
        # now attaches the customer's provider key to whatever presents a matching
        # token, so a guessable one would hand that key to anyone who typed the path.
        job_token = secrets.token_urlsafe(32)
        provider = artifact.spec.base_urls[0].provider
        published = self._publish_check_policy(artifact, job_token=job_token, provider=provider)

        env = {
            base.env_var: arm_base_url(self.gateway_url, job_token, _CHECK_VARIANT, base.provider)
            for base in artifact.spec.base_urls
        }
        env.update(cache_disabling_env(artifact.spec.output_format))
        # A placeholder, not a credential: most harnesses refuse to make a request with
        # no key set, so without this the gateway never sees a call to attach the real
        # key to. promptfoo failed exactly this way — "Missing ANTHROPIC_API_KEY", no
        # request attempted, nothing for the gateway to fix.
        env.update(managed_key_env(base.provider for base in artifact.spec.base_urls))
        launcher = SandboxLauncher(
            artifact=artifact, gateway_url=self.gateway_url, client=self.sandbox_client
        )
        try:
            result = launcher(
                command=artifact.spec.command,
                env=env,
                timeout_seconds=artifact.spec.timeout_seconds,
            )
        except AtmError as exc:
            return _CheckOutcome(False, f"the suite could not be run: {exc}")
        finally:
            if published and self.check_policies is not None:
                self.check_policies.withdraw()

        if result.timed_out:
            return _CheckOutcome(
                False, f"the suite did not finish within {artifact.spec.timeout_seconds}s"
            )
        if result.exit_code != 0:
            return _CheckOutcome(
                False,
                f"the suite exited {result.exit_code}. Under this egress tier it can "
                "reach the valuemaxx gateway and nothing else, so a network call to "
                "anything undeclared will fail here and succeed on your machine"
                + ("" if published else _NO_KEY_HINT),
            )
        if result.output is None:
            return _CheckOutcome(
                False,
                f"the suite ran but wrote nothing to {artifact.spec.output_path!r}; "
                "that path is where we read the verdict from" + ("" if published else _NO_KEY_HINT),
            )
        return _CheckOutcome(True, "the suite ran and wrote its results")

    def _publish_check_policy(
        self, artifact: EvalArtifact, *, job_token: str, provider: str
    ) -> bool:
        """Tell the gateway about the check's arm. Returns whether a key went with it.

        ONE arm, patching nothing. A check answers "can this suite run here at all",
        not "is a candidate as good", so there is no model to swap — the arm exists
        only so the gateway recognises the request and attaches the credential.

        Publishing without a key is still worth doing, but the caller is told, because
        a suite that cannot authenticate fails in a way that looks like the suite's
        fault rather than a missing key.
        """
        if self.check_policies is None:
            return False
        key = (
            self.resolve_provider_key(artifact.tenant_id, provider)
            if self.resolve_provider_key is not None
            else None
        )
        policy: dict[str, object] = {
            "experimentId": f"check-{artifact.call_site_id}",
            "jobToken": job_token,
            "provider": provider,
            "callSiteId": artifact.call_site_id,
            "arms": [{"variant": _CHECK_VARIANT, "patch": {}}],
        }
        if key is not None:
            policy["providerKey"] = key
        self.check_policies.publish(policy)
        return key is not None

    def discover_agents(self, calls: Sequence[CapturedCall]) -> tuple[ClusterCandidate, ...]:
        """Cluster captured calls into agent/prompt clusters (every cluster unconfirmed)."""
        return discover_clusters(calls, embedder=self.embedder)

    def estimate_eval_cost(
        self,
        *,
        model: str,
        cases: Sequence[str],
        input_price_per_1k: Decimal,
        output_price_per_1k: Decimal,
    ) -> CostEstimate:
        """Estimate the phase-1 (smoke) cost for a candidate — exact input, sampled output."""
        return estimate_smoke_cost(
            provider=self.provider,
            model=model,
            cases=cases,
            input_price_per_1k=input_price_per_1k,
            output_price_per_1k=output_price_per_1k,
        )

    def estimate_full_run(
        self,
        *,
        phase1_approved: bool,
        model: str,
        cases: Sequence[str],
        input_price_per_1k: Decimal,
        output_price_per_1k: Decimal,
    ) -> CostEstimate:
        """Estimate the phase-2 (full-run) cost — refused unless phase 1 was approved.

        Enforces ``two_phase_gate_ordered`` through the costgate: a phase-1 approval
        flag of ``False`` raises rather than estimating the expensive stage.
        """
        phase1 = Phase1Approval(
            estimate=self.estimate_eval_cost(
                model=model,
                cases=cases[:1] or cases,
                input_price_per_1k=input_price_per_1k,
                output_price_per_1k=output_price_per_1k,
            ),
            approved=phase1_approved,
            auto_approved=False,
        )
        return estimate_full_run_cost(
            phase1=phase1,
            provider=self.provider,
            model=model,
            cases=cases,
            input_price_per_1k=input_price_per_1k,
            output_price_per_1k=output_price_per_1k,
        )

    def build_replay_case_set_for(
        self,
        tenant_id: TenantId,
        *,
        candidate: ProviderKeyRef,
        incumbent_model: str,
        candidate_model: str,
        call_site_id: str | None = None,
        max_cases: int = DEFAULT_REPLAY_CASES,
    ) -> CaseSet:
        """Replay this tenant's captured prompts against ``candidate_model``.

        This SPENDS TOKENS — one live candidate call per case — so it is bounded by
        ``max_cases`` and only reached once the operator has approved the cost gate.
        Returns an empty set (with a reason) when no prompts were captured, which is
        the default until a host opts into content capture.
        """
        if self.raw_record_repo is None:
            return CaseSet(
                cases=(),
                has_outcome_labels=False,
                has_human_labels=False,
                reason="no raw-record repository wired; cannot read captured prompts",
            )
        if self.candidate_runner_factory is None:
            return CaseSet(
                cases=(),
                has_outcome_labels=False,
                has_human_labels=False,
                reason="no provider-specific candidate runner wired; cannot replay prompts",
            )
        # Filtering happens after the repository boundary because raw payloads are
        # intentionally schema-light. Read a bounded but generous window so interleaved
        # agents/models do not starve the requested workload's sample.
        records = list(self.raw_record_repo.list_recent(tenant_id, max(max_cases * 100, 1000)))
        eligible_run_ids: frozenset[str] | None = None
        if self.outcome_repo is not None:
            outcomes = self.outcome_repo.list_in_window(tenant_id, _EPOCH, _FOREVER)
            eligible_run_ids = frozenset(
                str(outcome.binding.run_id)
                for outcome in outcomes
                if outcome.signal_class is SignalClass.OUTCOME_CONFIRMED
                and outcome.binding.run_id is not None
                and outcome.binding.tier in {BindingTier.EXACT, BindingTier.DETERMINISTIC}
            )
        runner = self.candidate_runner_factory.create(candidate)
        samples = parse_samples(
            records,
            incumbent_model=incumbent_model,
            call_site_id=call_site_id,
            eligible_run_ids=eligible_run_ids,
        )
        result = build_replay_case_set(
            samples,
            runner=runner,
            candidate_model=candidate_model,
            max_cases=max_cases,
        )
        if self.cost_repo is None or result.is_empty:
            return result
        successful_case_ids = {case_id for case_id, _, _ in result.cases}
        successful_run_ids = {
            sample.run_id
            for sample in samples
            if sample.record_id in successful_case_ids and sample.run_id is not None
        }
        if not successful_run_ids:
            return result
        events = self.cost_repo.list_in_window(tenant_id, _EPOCH, _FOREVER)
        incumbent_latency_ms = tuple(
            float(event.latency_ms)
            for event in events
            if str(event.run_id) in successful_run_ids
            and event.model == incumbent_model
            and event.latency_ms is not None
            and (call_site_id is None or event.call_site_id == call_site_id)
        )
        return replace(result, incumbent_latency_ms=incumbent_latency_ms)

    def estimate_switch_for(
        self,
        tenant_id: TenantId,
        *,
        incumbent_model: str,
        candidate_model: str,
        candidate_provider: str,
        call_site_id: str | None = None,
    ) -> SwitchEstimateResult:
        """Project the cost of serving this tenant's own traffic on another model.

        Reprices the incumbent's OBSERVED token vectors, so the answer reflects this
        workload's actual cache/output mix rather than a headline rate ratio.
        """
        if self.cost_repo is None or self.pricebook is None or self.price is None:
            return SwitchEstimateResult(
                estimate=None,
                reason="cost repository or pricebook not wired; cannot estimate a switch",
            )
        events = list(self.cost_repo.list_in_window(tenant_id, _EPOCH, _FOREVER))
        if call_site_id is not None:
            events = [event for event in events if event.call_site_id == call_site_id]
        return estimate_switch(
            events,
            incumbent_model=incumbent_model,
            candidate_model=candidate_model,
            candidate_provider=candidate_provider,
            pricebook=self.pricebook,
            price=self.price,
            at=datetime.now(UTC),
        )

    def discover_switch_candidates(
        self,
        tenant_id: TenantId,
        *,
        incumbent_model: str,
        call_site_id: str | None = None,
        limit: int = 5,
    ) -> tuple[SwitchEstimate, ...]:
        """Price-rank candidates from the live pricebook against observed traffic.

        This only creates a shortlist. It does not claim quality parity or authorize a
        switch; each candidate still has to pass replay and outcome evaluation.
        """
        if self.cost_repo is None or self.pricebook is None or self.price is None:
            return ()
        events = list(self.cost_repo.list_in_window(tenant_id, _EPOCH, _FOREVER))
        if call_site_id is not None:
            events = [event for event in events if event.call_site_id == call_site_id]
        return discover_switches(
            events,
            incumbent_model=incumbent_model,
            pricebook=self.pricebook,
            price=self.price,
            at=datetime.now(UTC),
            limit=limit,
        )

    def build_case_set_for(self, tenant_id: TenantId) -> CaseSet:
        """Build the graded-case set from this tenant's recorded outcomes.

        Returns an EMPTY set (with a reason) when there is nothing real to grade —
        no outcome repository wired, or no bound outcomes carrying comparable output.
        The caller passes it through so the funnel falls back to the built-in cases
        WITHOUT claiming outcome/human labels for them.
        """
        if self.outcome_repo is None:
            return CaseSet(
                cases=(),
                has_outcome_labels=False,
                has_human_labels=False,
                reason="no outcome repository wired; cannot read recorded outcomes",
            )
        return build_case_set(list(self.outcome_repo.list_in_window(tenant_id, _EPOCH, _FOREVER)))

    def run_eval_funnel(
        self,
        *,
        tenant_id: TenantId,
        incumbent_model: str,
        candidate: ProviderKeyRef,
        candidate_model: str,
        label_source: LabelSource,
        cases: Sequence[tuple[str, str, str]] | None = None,
        case_set: CaseSet | None = None,
        call_site_id: str | None = None,
        criterion: str = "",
        criteria: Sequence[EvalCriterion] = (),
        max_latency_factor: Decimal | None = None,
        persist: bool = True,
    ) -> EvalRecommendation:
        """Run the funnel end to end over fakes and persist a tenant-scoped recommendation.

        Grades each case on the selected ground-truth rung (honest grade cap), builds
        the diffable recommendation artifact (``auto_switch=False``), persists it under
        the tenant scope, and returns it. ``cases`` is a sequence of
        ``(case_id, incumbent_output, candidate_output)``; a small default set is used
        when none is supplied.

        The ``candidate`` key ref is the provider-key reference — it carries no
        plaintext and is never logged or persisted (the recommendation has no key field).
        """
        # Ground truth is DERIVED, not asserted. These flags select the evidence rung
        # (see grade.py) and the rung caps the grade, so hardcoding them made every run
        # claim `reliable` no matter what evidence existed. With a real case set we
        # claim only what it actually carries; without one we fall back to the built-in
        # cases and must NOT claim outcome/human labels for them.
        # The flags must describe the cases ACTUALLY graded. An empty-but-present case
        # set still reported `has_outcome_labels=True` (bound outcomes existed, they
        # just carried no comparable text), which then labelled the FABRICATED fallback
        # cases as outcome-labelled — the exact over-claim this change exists to remove.
        use_real = case_set is not None and not case_set.is_empty
        selected = (
            case_set.cases if use_real and case_set is not None else (cases or _default_cases())
        )
        has_outcome_labels = (
            case_set.has_outcome_labels if use_real and case_set is not None else False
        )
        has_human_labels = case_set.has_human_labels if use_real and case_set is not None else False

        # A run grades against typed text AND an imported suite (a promptfoo import is
        # typically dozens of rules). A case must satisfy EVERY criterion: meeting four
        # of five is not meeting the bar, and averaging would let a strong score on one
        # hide a failure on another. Empty falls back to the generic parity rubric, so
        # an unspecified eval is unchanged.
        all_criteria = compile_criteria([criterion], imported=criteria)
        if not all_criteria:
            # No criterion given: grade on the generic parity question rather than on
            # nothing. An empty set would leave every case with no check to fail, so
            # the run would pass silently — a false green, which is the one outcome
            # worse than a low grade.
            all_criteria = (compile_criterion(""),)

        graded: list[CaseGrade] = []
        for case_id, incumbent_out, candidate_out in selected:
            # Exact checks run FIRST across EVERY criterion and are authoritative:
            # counting words is arithmetic, and an LLM asked to count is slower,
            # costlier and less reliable. One exact failure fails the case outright —
            # the judge cannot overrule a fact.
            deterministic_ok = all(c.evaluate_deterministic(candidate_out)[0] for c in all_criteria)
            if not deterministic_ok:
                graded.append(
                    CaseGrade(
                        case_id=case_id,
                        candidate_model=candidate_model,
                        incumbent_prediction=incumbent_out,
                        candidate_prediction=candidate_out,
                        passed=False,
                        # A deterministic failure is a FACT, so it is recorded on the
                        # weakest rung: it proves the candidate broke the requirement,
                        # not that we have strong evidence about quality overall.
                        label_source=LabelSource.REFERENCE,
                        grade=EvalGrade.DIRECTIONAL,
                    )
                )
                continue
            # Judge every criterion that still needs one; the case passes only if all
            # of them pass. `grade_case` scores one rubric, so a multi-criterion run
            # walks them and stops at the first failure — a later pass cannot redeem an
            # earlier failure.
            judged_criteria = [c for c in all_criteria if c.judge_required]
            if not judged_criteria:
                # Every clause was decidable exactly and all of them passed, so there is
                # nothing left for a judge to weigh in on. Calling one anyway would spend
                # tokens to re-answer a question arithmetic already settled — and would
                # let a fuzzy score contradict a fact.
                graded.append(
                    CaseGrade(
                        case_id=case_id,
                        candidate_model=candidate_model,
                        incumbent_prediction=incumbent_out,
                        candidate_prediction=candidate_out,
                        passed=True,
                        label_source=LabelSource.REFERENCE,
                        grade=EvalGrade.DIRECTIONAL,
                    )
                )
                continue
            case_grade = None
            for criterion_to_judge in judged_criteria:
                case_grade = grade_case(
                    GradeInputs(
                        case_id=case_id,
                        candidate_model=candidate_model,
                        incumbent_prediction=incumbent_out,
                        candidate_prediction=candidate_out,
                        task_type=_TASK_FOR_LABEL[label_source],
                        has_outcome_labels=has_outcome_labels,
                        has_human_labels=has_human_labels,
                        # The judge is always available and always capped at
                        # `directional` by the rung table — this is the honest floor,
                        # not a claim of strong evidence.
                        judge_validated=True,
                        rubric=criterion_to_judge.rubric,
                    ),
                    validator=self.validator,
                    judge=self.judge,
                    # Only meaningful when human labels exist; claiming a verdict nobody
                    # gave would manufacture agreement.
                    human_verdict=has_human_labels,
                )
                if not case_grade.passed:
                    # A failure is final for this case: stop judging (and stop paying)
                    # the moment one requirement is broken.
                    break
            if case_grade is not None:
                graded.append(case_grade)

        switch = self.estimate_switch_for(
            tenant_id,
            incumbent_model=incumbent_model,
            candidate_model=candidate_model,
            candidate_provider=candidate.provider,
            call_site_id=call_site_id,
        ).estimate
        experiment_cost, experiment_breakdown, experiment_complete, experiment_note = (
            self._price_replay_experiment(
                provider=candidate.provider,
                model=candidate_model,
                case_set=case_set,
            )
        )
        recommendation = build_recommendation(
            RecommendationInputs(
                tenant_id=tenant_id,
                candidate_model=candidate_model,
                incumbent_model=incumbent_model,
                graded_cases=graded,
                incumbent_latency=(
                    None
                    if not case_set or not case_set.incumbent_latency_ms
                    else _latency_percentiles(case_set.incumbent_latency_ms)
                ),
                candidate_latency=(
                    None
                    if not case_set or not case_set.candidate_latency_ms
                    else _latency_percentiles(case_set.candidate_latency_ms)
                ),
                max_latency_factor=max_latency_factor,
                incumbent_observed_usd=None if switch is None else switch.incumbent_usd,
                candidate_repriced_usd=None if switch is None else switch.candidate_usd,
                pareto=(),
                human_label_count=len(selected) if has_human_labels else 0,
                experiment_cost_usd=experiment_cost,
                experiment_cost_breakdown=experiment_breakdown,
                experiment_cost_complete=experiment_complete,
                experiment_cost_note=experiment_note,
            )
        )
        # The provider key reference never touches the persisted artifact.
        assert candidate.secret_ref  # the ref is used to run, never stored on the rec
        if persist:
            self.recommendation_repo.upsert(tenant_id, recommendation)
        return recommendation

    def run_automatic_eval_funnel(
        self,
        *,
        tenant_id: TenantId,
        incumbent_model: str,
        provider_secret_refs: Mapping[str, str],
        label_source: LabelSource,
        call_site_id: str | None = None,
        criterion: str = "",
        criteria: Sequence[EvalCriterion] = (),
        max_latency_factor: Decimal | None = None,
        max_candidates: int = 3,
    ) -> EvalRecommendation | None:
        """Price-shortlist and live-test several candidates, then persist the winner.

        Discovery is automatic but deliberately bounded: models must be cheaper on
        the incumbent's observed token mix and have a caller-supplied secret reference
        for their provider. Every shortlisted model still earns quality and latency on
        the same captured workload; list price or a generic benchmark never promotes
        a model by itself.
        """
        if max_candidates <= 0:
            raise ValueError("automatic eval max_candidates must be positive")
        # Ask for a wider price shortlist because models whose provider has no key are
        # ineligible for a live test. The cap below still bounds paid candidate calls.
        shortlist = self.discover_switch_candidates(
            tenant_id,
            incumbent_model=incumbent_model,
            call_site_id=call_site_id,
            limit=max(max_candidates * 4, max_candidates),
        )
        tested: list[tuple[SwitchEstimate, EvalRecommendation]] = []
        skipped: list[str] = []
        trials: list[EvalCandidateTrial] = []
        for estimate in shortlist:
            secret_ref = provider_secret_refs.get(estimate.candidate_provider)
            if not secret_ref:
                skipped.append(f"{estimate.candidate_provider}/{estimate.candidate_model}:no_key")
                trials.append(_skipped_trial(estimate=estimate, reason="no_provider_key_reference"))
                continue
            candidate = ProviderKeyRef(
                provider=estimate.candidate_provider,
                secret_ref=secret_ref,
            )
            case_set = self.build_replay_case_set_for(
                tenant_id,
                candidate=candidate,
                incumbent_model=incumbent_model,
                candidate_model=estimate.candidate_model,
                call_site_id=call_site_id,
            )
            if case_set.is_empty:
                skipped.append(
                    f"{estimate.candidate_provider}/{estimate.candidate_model}:no_replay_evidence"
                )
                trials.append(_skipped_trial(estimate=estimate, reason="no_replay_evidence"))
                continue
            recommendation = self.run_eval_funnel(
                tenant_id=tenant_id,
                incumbent_model=incumbent_model,
                candidate=candidate,
                candidate_model=estimate.candidate_model,
                label_source=label_source,
                case_set=case_set,
                call_site_id=call_site_id,
                criterion=criterion,
                criteria=criteria,
                max_latency_factor=max_latency_factor,
                persist=False,
            )
            tested.append((estimate, recommendation))
            trials.append(_tested_trial(estimate=estimate, recommendation=recommendation))
            if len(tested) >= max_candidates:
                break
        if not tested:
            return None

        passing = [item for item in tested if item[1].recommended_model is not None]
        # Discovery is already cheapest-first, but key this explicitly so selection
        # remains correct if shortlist ordering changes later.
        selected_estimate, selected = min(
            passing or tested,
            key=lambda item: (item[0].candidate_usd, item[0].candidate_model),
        )
        del selected_estimate
        tested_summary = ",".join(
            f"{estimate.candidate_provider}/{estimate.candidate_model}:"
            f"{'pass' if rec.recommended_model is not None else 'fail'}"
            for estimate, rec in tested
        )
        selection_note = (
            f"; selection=automatic; tested_candidates={tested_summary}; "
            f"skipped_candidates={','.join(skipped) or 'none'}"
        )
        priced = [
            rec.experiment_cost_usd for _, rec in tested if rec.experiment_cost_usd is not None
        ]
        aggregate_cost = sum(priced, Decimal(0)) if priced else None
        aggregate_breakdown: dict[str, Decimal] = {}
        for _, rec in tested:
            for model, cost in rec.experiment_cost_breakdown.items():
                aggregate_breakdown[model] = aggregate_breakdown.get(model, Decimal(0)) + cost
        aggregate_complete = bool(tested) and all(rec.experiment_cost_complete for _, rec in tested)
        selected = selected.model_copy(
            update={
                "methodology": selected.methodology + selection_note,
                "experiment_cost_usd": aggregate_cost,
                "experiment_cost_breakdown": aggregate_breakdown,
                "experiment_cost_complete": aggregate_complete,
                "experiment_cost_note": (
                    "all candidate replay calls across the automatic search; judge cost excluded"
                    if aggregate_complete
                    else "partial candidate replay cost; provider usage or pricing missing; "
                    "judge cost excluded"
                ),
                "candidate_trials": tuple(trials),
            }
        )
        self.recommendation_repo.upsert(tenant_id, selected)
        return selected

    def _price_replay_experiment(
        self,
        *,
        provider: str,
        model: str,
        case_set: CaseSet | None,
    ) -> tuple[Decimal | None, dict[str, Decimal], bool, str]:
        """Price provider-reported usage for every paid candidate replay call."""
        if case_set is None or not case_set.candidate_usage:
            return None, {}, False, "provider usage unavailable; judge cost excluded"
        if self.pricebook is None or self.price is None:
            return None, {}, False, "pricebook not wired; judge cost excluded"
        card = _model_price_card(self.pricebook, provider=provider, model=model)
        if card is None:
            return None, {}, False, f"no price card for {provider}/{model}; judge cost excluded"
        total = Decimal(0)
        complete = len(case_set.candidate_usage) == len(case_set.cases)
        for tokens in case_set.candidate_usage:
            cost, warnings = self.price(tokens, card)
            total += cost
            # Reasoning tokens are embedded in output by TokenVector invariant and
            # therefore already paid at the output rate. Cards intentionally omit a
            # separate reasoning rate; treating that expected warning as unpriced
            # spend incorrectly marks complete experiments partial.
            coverage_warnings = tuple(
                warning
                for warning in warnings
                if not warning.startswith("unpriced_token_class: reasoning")
            )
            if coverage_warnings:
                complete = False
        key = f"{provider}/{model}"
        note = (
            "all candidate replay calls priced from provider usage; judge cost excluded"
            if complete
            else "partial replay usage or unpriced token class; judge cost excluded"
        )
        return total, {key: total}, complete, note

    def get_recommendation(
        self, *, tenant_id: TenantId, incumbent_model: str
    ) -> EvalRecommendation | None:
        """Return the latest recommendation for an incumbent in the tenant scope, or None."""
        rows = self.recommendation_repo.list_for_incumbent(tenant_id, incumbent_model)
        return rows[-1] if rows else None


# A reconstructible task type for outcome/human rungs; open-ended for judge/reference,
# so the funnel exercises the honest rung selection per label source.
_TASK_FOR_LABEL: dict[LabelSource, TaskType] = {
    LabelSource.OUTCOME_LABEL: TaskType.CLASSIFICATION,
    LabelSource.HUMAN_LABELED: TaskType.SUMMARIZATION,
    LabelSource.LLM_JUDGE: TaskType.OPEN_ENDED,
    LabelSource.REFERENCE: TaskType.OPEN_ENDED,
}


# The full recorded window: the funnel grades whatever outcomes exist, and the case
# cap (not a time bound) is what keeps a run affordable.
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_FOREVER = datetime(9999, 12, 31, tzinfo=UTC)


def _default_cases() -> list[tuple[str, str, str]]:
    """A small default graded set: mostly at parity, a couple of disagreements."""
    cases = [(f"c{i}", "resolved", "resolved") for i in range(18)]
    cases.extend((f"c{i}", "resolved", "escalated") for i in range(18, 20))
    return cases


def _latency_percentiles(samples: tuple[float, ...]) -> Percentiles:
    """Compute latency percentiles without exposing a mutable collection."""
    return percentiles(list(samples))


def _skipped_trial(*, estimate: SwitchEstimate, reason: str) -> EvalCandidateTrial:
    return EvalCandidateTrial(
        provider=estimate.candidate_provider,
        model=estimate.candidate_model,
        disposition=EvalCandidateDisposition.SKIPPED,
        skip_reason=reason,
        candidate_repriced_usd=estimate.candidate_usd,
        estimated_savings_usd=estimate.incumbent_usd - estimate.candidate_usd,
        decision_reason=reason,
    )


def _tested_trial(
    *, estimate: SwitchEstimate, recommendation: EvalRecommendation
) -> EvalCandidateTrial:
    return EvalCandidateTrial(
        provider=estimate.candidate_provider,
        model=estimate.candidate_model,
        disposition=(
            EvalCandidateDisposition.PASSED
            if recommendation.recommended_model is not None
            else EvalCandidateDisposition.FAILED
        ),
        case_count=recommendation.case_count,
        grade=recommendation.grade,
        parity=recommendation.parity,
        parity_ci95=recommendation.parity_ci95,
        candidate_repriced_usd=recommendation.candidate_repriced_usd,
        estimated_savings_usd=recommendation.estimated_savings_usd,
        latency_p50_ms=recommendation.latency_p50_ms,
        latency_p95_ms=recommendation.latency_p95_ms,
        latency_p99_ms=recommendation.latency_p99_ms,
        latency_constraint_met=recommendation.latency_constraint_met,
        experiment_cost_usd=recommendation.experiment_cost_usd,
        experiment_cost_complete=recommendation.experiment_cost_complete,
        decision_reason=recommendation.decision_reason,
    )


def _model_price_card(pricebook: PriceBook, *, provider: str, model: str) -> PriceCard | None:
    """Resolve an exact or longest-family-prefix price card effective now."""
    now = datetime.now(UTC)
    candidates = [
        card
        for card in pricebook.cards
        if card.provider == provider
        and card.effective_from <= now
        and (card.model == model or model.startswith(card.model))
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda card: (len(card.model), card.effective_from))


__all__ = ["EvalService"]
