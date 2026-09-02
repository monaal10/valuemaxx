"""Replay — re-run a host's REAL captured prompts against a candidate model.

This is what makes an eval mean something. Before it, a "case" was a pair of
pre-stored strings and the candidate model was never invoked at all: a recommendation
compared text the host happened to record, not what the candidate would actually
produce. `AnthropicEvalProvider.complete()` existed and nothing called it.

Replay closes that. For each captured call we have the prompt and the incumbent's
recorded response; we send the SAME prompt to the candidate and grade its real output
against the incumbent's real output. That is the only construction under which
"would a cheaper model hold this outcome" is a question about the host's workload
rather than about fixtures.

Three properties this deliberately preserves:

* **It spends money, so it is bounded.** Every case is one live call to the candidate.
  `max_cases` caps the run and the operator approves an estimate before it happens —
  an unbounded replay over a busy tenant is a surprise invoice.
* **A failed candidate call is not a passing case.** If the candidate errors we drop
  the case and say so, rather than scoring it as agreement (which would make an
  unreliable model look cheap AND equivalent).
* **No content, no replay.** Prompts exist only when the host opted into content
  capture. Absent them we return an empty set with a reason — never a fabricated
  prompt, because a plausible-looking eval over invented inputs is worse than none.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from time import perf_counter
from typing import TYPE_CHECKING, Protocol, cast

from valuemaxx.eval.cases import CaseSet

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from valuemaxx.core import TokenVector
    from valuemaxx.domain import ProviderKeyRef

_LOG = logging.getLogger(__name__)

# Replay is the expensive path: one live candidate call per case. Ten is enough to see
# a parity signal and small enough that an operator approving the gate is not surprised.
DEFAULT_REPLAY_CASES = 10


class CandidateRunner(Protocol):
    """Runs one prompt against the candidate model (the live half of replay)."""

    def complete(self, *, model: str, prompt: str) -> str:
        """Return the candidate's output for ``prompt``."""
        ...


@dataclass(frozen=True, slots=True)
class CandidateCompletion:
    """Candidate output plus provider-reported usage for honest experiment costing."""

    output: str
    tokens: TokenVector


class UsageReportingCandidateRunner(Protocol):
    """Optional richer candidate seam implemented by production provider runners."""

    def complete_with_usage(self, *, model: str, prompt: str) -> CandidateCompletion:
        """Return candidate output and the provider's token vector."""
        ...


class CandidateRunnerFactory(Protocol):
    """Creates an isolated live runner for one provider/key reference."""

    def create(self, candidate: ProviderKeyRef) -> CandidateRunner:
        """Resolve the secret at run time and return a provider-specific runner."""
        ...


@dataclass(frozen=True, slots=True)
class ReplaySample:
    """One captured call: the prompt and what the incumbent actually answered."""

    record_id: str
    prompt: str
    incumbent_output: str
    run_id: str | None = None


def parse_samples(
    records: Sequence[tuple[str, object]],
    *,
    incumbent_model: str | None = None,
    call_site_id: str | None = None,
    eligible_run_ids: frozenset[str] | None = None,
) -> tuple[ReplaySample, ...]:
    """Turn scoped raw records into replay samples, skipping incomplete/mismatched rows.

    A record missing prompt or response is not an error — it is the content-capture-off
    default — so it is skipped silently rather than failing the run.
    """
    samples: list[ReplaySample] = []
    for record_id, payload in records:
        if not isinstance(payload, dict):
            continue
        typed = cast("dict[str, object]", payload)
        if incumbent_model is not None and typed.get("model") != incumbent_model:
            continue
        if call_site_id is not None and typed.get("call_site_id") != call_site_id:
            continue
        if eligible_run_ids is not None:
            run_id = typed.get("run_id")
            if not isinstance(run_id, str) or run_id not in eligible_run_ids:
                continue
        prompt = typed.get("prompt")
        response = typed.get("response")
        raw_run_id = typed.get("run_id")
        if not isinstance(prompt, str) or not isinstance(response, str):
            continue
        if prompt == "" or response == "":
            continue
        samples.append(
            ReplaySample(
                record_id=record_id,
                prompt=prompt,
                incumbent_output=response,
                run_id=raw_run_id if isinstance(raw_run_id, str) else None,
            )
        )
    return tuple(samples)


def build_replay_case_set(
    samples: Sequence[ReplaySample],
    *,
    runner: CandidateRunner,
    candidate_model: str,
    max_cases: int = DEFAULT_REPLAY_CASES,
    monotonic: Callable[[], float] = perf_counter,
) -> CaseSet:
    """Run each sample's prompt through the candidate and build graded cases.

    Returns cases of ``(record_id, incumbent_output, candidate_output)`` where the
    candidate output is a LIVE result, not stored text.

    Ground truth: replay produces a real side-by-side comparison, but nobody has
    labelled whether the candidate's answer was *correct* — so human labels are never
    claimed, and outcome labels are claimed only by the caller that knows its outcomes
    are bound. Replay alone earns the judge rung, which caps at `directional`. Calling
    it `reliable` would be exactly the over-claim this codebase keeps guarding against.
    """
    if not samples:
        return CaseSet(
            cases=(),
            has_outcome_labels=False,
            has_human_labels=False,
            reason=(
                "no captured prompts to replay — enable content capture "
                "(`captureContent`) so the funnel can re-run real prompts against a "
                "candidate instead of comparing stored strings"
            ),
        )

    cases: list[tuple[str, str, str]] = []
    candidate_latency_ms: list[float] = []
    candidate_usage: list[TokenVector] = []
    failed = 0
    for sample in samples[:max_cases]:
        usage: TokenVector | None = None
        try:
            started_at = monotonic()
            usage_runner = (
                cast("UsageReportingCandidateRunner", runner)
                if hasattr(type(runner), "complete_with_usage")
                else None
            )
            if usage_runner is not None:
                completion = usage_runner.complete_with_usage(
                    model=candidate_model, prompt=sample.prompt
                )
                candidate_output = completion.output
                usage = completion.tokens
            else:
                candidate_output = runner.complete(model=candidate_model, prompt=sample.prompt)
            elapsed_ms = (monotonic() - started_at) * 1000.0
        except Exception:
            # Dropping is the honest move: scoring a failed call as agreement would make
            # an unreliable candidate look both cheaper AND equivalent.
            _LOG.warning(
                "valuemaxx eval: candidate %s failed on case %s; dropping the case",
                candidate_model,
                sample.record_id,
            )
            failed += 1
            continue
        cases.append((sample.record_id, sample.incumbent_output, candidate_output))
        candidate_latency_ms.append(elapsed_ms)
        if usage is not None:
            candidate_usage.append(usage)

    if not cases:
        return CaseSet(
            cases=(),
            has_outcome_labels=False,
            has_human_labels=False,
            reason=f"every candidate call failed ({failed} attempted)",
        )

    return CaseSet(
        cases=tuple(cases),
        has_outcome_labels=False,
        has_human_labels=False,
        reason=(f"{failed} case(s) dropped: the candidate call failed" if failed else None),
        candidate_latency_ms=tuple(candidate_latency_ms),
        candidate_usage=tuple(candidate_usage),
    )


__all__ = [
    "DEFAULT_REPLAY_CASES",
    "CandidateCompletion",
    "CandidateRunner",
    "CandidateRunnerFactory",
    "ReplaySample",
    "UsageReportingCandidateRunner",
    "build_replay_case_set",
    "parse_samples",
]
