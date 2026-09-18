"""Production implementations of the eval funnel's injected seams.

The funnel is pure over three protocols — :class:`~valuemaxx.core.context.LlmJudge`,
:class:`~valuemaxx.eval.costgate.ProviderTokenizer` and
:class:`~valuemaxx.eval.types.ReconstructibilityValidator` — and until now only test
stubs implemented them, so ``run_eval_funnel`` could not actually run anywhere. These
are the real ones.

Two deliberate constraints:

* **HTTP is injected, never imported.** Like
  ``valuemaxx.reconciliation.provider_api``, the caller supplies a ``post`` callable.
  The package stays dependency-free and a test drives the whole funnel without a
  network or a monkey-patched client.
* **The candidate's key is passed by the CALLER, per run.** ``run_eval_funnel`` takes
  a ``candidate_secret_ref``, so a user evaluates a model with THEIR key and it is
  never persisted alongside the recommendation.

The judge is capped at the ``directional`` evidence rung by the funnel itself (§8.2) —
an LLM grading an LLM is a signal, not a measurement, and nothing here may promote it.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast

from valuemaxx.core import AtmError, TokenVector
from valuemaxx.eval.replay import CandidateCompletion
from valuemaxx.eval.types import TaskType, is_reconstructible_task

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from valuemaxx.domain import ProviderKeyRef

    KeyResolver = Callable[[ProviderKeyRef], str]

_LOG = logging.getLogger(__name__)

# Keep an eval bounded. A judge asked for a score returns a number, not an essay, and
# a runaway max_tokens on a graded case is real money for no extra signal.
_JUDGE_MAX_TOKENS = 16
_SAMPLE_MAX_TOKENS = 512


class HttpPost(Protocol):
    """The injected HTTP seam: POST JSON, return the decoded body."""

    def post(self, url: str, headers: Mapping[str, str], body: Mapping[str, object]) -> object:
        """POST ``body`` as JSON to ``url``; return the decoded response."""
        ...


class ProviderCallError(AtmError):
    """A candidate-provider call failed or returned an unusable shape."""


def _text_from_anthropic(payload: object) -> str:
    """Pull the assistant text out of an Anthropic messages response."""
    if not isinstance(payload, dict):
        raise ProviderCallError(f"anthropic: expected an object response, got {type(payload)}")
    typed = cast("dict[str, object]", payload)
    content = typed.get("content")
    if not isinstance(content, list):
        raise ProviderCallError("anthropic: response has no content list")
    parts: list[str] = []
    for raw_block in cast("list[object]", content):
        if not isinstance(raw_block, dict):
            continue
        block = cast("dict[str, object]", raw_block)
        if block.get("type") == "text":
            parts.append(str(block.get("text", "")))
    return "".join(parts)


def _usage_output_tokens(payload: object) -> int:
    """The provider's own output-token count — never a local re-tokenization."""
    if not isinstance(payload, dict):
        raise ProviderCallError("expected an object response")
    body = cast("dict[str, object]", payload)
    usage = body.get("usage")
    if not isinstance(usage, dict):
        raise ProviderCallError("response carries no usage block")
    typed = cast("dict[str, object]", usage)
    tokens = typed.get("output_tokens", typed.get("completion_tokens"))
    if not isinstance(tokens, int):
        raise ProviderCallError("usage block carries no integer output-token count")
    return tokens


def _text_from_chat_completions(payload: object, provider: str) -> str:
    """Pull assistant text from an OpenAI-compatible chat-completions response."""
    if not isinstance(payload, dict):
        raise ProviderCallError(f"{provider}: expected an object response")
    choices = cast("dict[str, object]", payload).get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ProviderCallError(f"{provider}: response has no choices")
    message = cast("dict[str, object]", choices[0]).get("message")
    if not isinstance(message, dict):
        raise ProviderCallError(f"{provider}: choice has no message")
    content = cast("dict[str, object]", message).get("content")
    if not isinstance(content, str):
        raise ProviderCallError(f"{provider}: message has no text content")
    return content


def _provider_tokens(payload: object, provider: str) -> TokenVector:
    """Parse provider-reported usage into the shared token vector; never retokenize."""
    if not isinstance(payload, dict):
        raise ProviderCallError(f"{provider}: expected an object response")
    usage = cast("dict[str, object]", payload).get("usage")
    if not isinstance(usage, dict):
        raise ProviderCallError(f"{provider}: response carries no usage block")
    typed = cast("dict[str, object]", usage)
    if provider == "anthropic":
        uncached = typed.get("input_tokens")
        output = typed.get("output_tokens")
        cache_read = typed.get("cache_read_input_tokens", 0)
        cache_write = typed.get("cache_creation_input_tokens", 0)
        if not all(isinstance(value, int) for value in (uncached, output, cache_read, cache_write)):
            raise ProviderCallError("anthropic: usage block is incomplete")
        return TokenVector.from_provider(
            total_input=cast("int", uncached) + cast("int", cache_read) + cast("int", cache_write),
            cache_read=cast("int", cache_read),
            cache_write_5m=cast("int", cache_write),
            cache_write_1h=0,
            output=cast("int", output),
            reasoning=0,
        )
    total_input = typed.get("prompt_tokens")
    output = typed.get("completion_tokens")
    cache_read: object = typed.get("prompt_cache_hit_tokens", 0)
    details = typed.get("prompt_tokens_details")
    if isinstance(details, dict):
        cache_read = cast("dict[str, object]", details).get("cached_tokens", cache_read)
    completion_details = typed.get("completion_tokens_details")
    reasoning: object = typed.get("reasoning_tokens", 0)
    if isinstance(completion_details, dict):
        reasoning = cast("dict[str, object]", completion_details).get("reasoning_tokens", reasoning)
    if not all(isinstance(value, int) for value in (total_input, output, cache_read, reasoning)):
        raise ProviderCallError(f"{provider}: usage block is incomplete")
    return TokenVector.from_provider(
        total_input=cast("int", total_input),
        cache_read=cast("int", cache_read),
        cache_write_5m=0,
        cache_write_1h=0,
        output=cast("int", output),
        reasoning=cast("int", reasoning),
    )


@dataclass(frozen=True, slots=True)
class _DirectCandidateRunner:
    """One provider/key-scoped replay runner; never persisted or shared globally."""

    http: HttpPost
    provider: str
    api_key: str

    def complete(self, *, model: str, prompt: str) -> str:
        """Run one prompt using the candidate provider's native HTTP contract."""
        if self.provider == "anthropic":
            payload = self.http.post(
                "https://api.anthropic.com/v1/messages",
                {
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                _anthropic_replay_body(model=model, captured=prompt),
            )
            return _text_from_anthropic(payload)
        if self.provider in {"deepseek", "openai"}:
            base = (
                "https://api.deepseek.com"
                if self.provider == "deepseek"
                else "https://api.openai.com/v1"
            )
            payload = self.http.post(
                f"{base}/chat/completions",
                {
                    "authorization": f"Bearer {self.api_key}",
                    "content-type": "application/json",
                },
                _openai_replay_body(model=model, captured=prompt),
            )
            return _text_from_chat_completions(payload, self.provider)
        raise ProviderCallError(f"candidate provider {self.provider!r} is not supported for replay")

    def complete_with_usage(self, *, model: str, prompt: str) -> CandidateCompletion:
        """Run one replay and retain provider usage for experiment-cost accounting."""
        if self.provider == "anthropic":
            payload = self.http.post(
                "https://api.anthropic.com/v1/messages",
                {
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                _anthropic_replay_body(model=model, captured=prompt),
            )
            return CandidateCompletion(
                output=_text_from_anthropic(payload),
                tokens=_provider_tokens(payload, "anthropic"),
            )
        if self.provider in {"deepseek", "openai"}:
            base = (
                "https://api.deepseek.com"
                if self.provider == "deepseek"
                else "https://api.openai.com/v1"
            )
            payload = self.http.post(
                f"{base}/chat/completions",
                {
                    "authorization": f"Bearer {self.api_key}",
                    "content-type": "application/json",
                },
                _openai_replay_body(model=model, captured=prompt),
            )
            return CandidateCompletion(
                output=_text_from_chat_completions(payload, self.provider),
                tokens=_provider_tokens(payload, self.provider),
            )
        raise ProviderCallError(f"candidate provider {self.provider!r} is not supported for replay")


def _openai_replay_body(*, model: str, captured: str) -> dict[str, object]:
    """Restore an opt-in captured OpenAI-compatible request for candidate replay.

    The gateway stores the body only when content capture is explicitly enabled.
    Reusing it preserves system/developer roles, tools and structured-output settings;
    only the candidate identity and streaming mode change. Older/plain-text records
    remain replayable through the single-user-message fallback.
    """
    try:
        decoded: object = json.loads(captured)
    except json.JSONDecodeError:
        decoded = None
    decoded_body = cast("dict[str, object]", decoded) if isinstance(decoded, dict) else {}
    if isinstance(decoded_body.get("messages"), list):
        body = dict(decoded_body)
        body["model"] = model
        # Eval needs one complete JSON response, not a stream. The captured stream
        # options are meaningless (and rejected by some providers) once stream=false.
        body["stream"] = False
        body.pop("stream_options", None)
        return body
    return {
        "model": model,
        "max_tokens": _SAMPLE_MAX_TOKENS,
        "messages": [{"role": "user", "content": captured}],
    }


def _anthropic_replay_body(*, model: str, captured: str) -> dict[str, object]:
    """Restore a captured Anthropic request without collapsing its system prompt."""
    try:
        decoded: object = json.loads(captured)
    except json.JSONDecodeError:
        decoded = None
    decoded_body = cast("dict[str, object]", decoded) if isinstance(decoded, dict) else {}
    if isinstance(decoded_body.get("messages"), list):
        body = dict(decoded_body)
        body["model"] = model
        body["stream"] = False
        body.pop("stream_options", None)
        if "max_tokens" not in body:
            alternate = body.pop("max_completion_tokens", None)
            body["max_tokens"] = alternate if isinstance(alternate, int) else _SAMPLE_MAX_TOKENS
        return body
    return {
        "model": model,
        "max_tokens": _SAMPLE_MAX_TOKENS,
        "messages": [{"role": "user", "content": captured}],
    }


@dataclass(frozen=True, slots=True)
class ProviderCandidateRunnerFactory:
    """Resolve a BYO secret reference and create a native provider replay runner."""

    http: HttpPost
    resolve: KeyResolver | None = None
    """How a secret reference becomes a key. ``None`` reads the environment, which
    is what a self-hosted deployment wants. A hosted deployment injects a resolver
    that also reads the tenant's stored keys — the customer cannot set an
    environment variable on our servers, so without one their own key is unusable."""

    def create(self, candidate: ProviderKeyRef) -> _DirectCandidateRunner:
        """Resolve the referenced secret only for the lifetime of this run."""
        from valuemaxx.eval.costgate import resolve_provider_key

        resolver = self.resolve if self.resolve is not None else resolve_provider_key
        return _DirectCandidateRunner(
            http=self.http,
            provider=candidate.provider,
            api_key=resolver(candidate),
        )


@dataclass(frozen=True, slots=True)
class AnthropicEvalProvider:
    """Anthropic-backed :class:`ProviderTokenizer` + :class:`LlmJudge`.

    ``count_input_tokens`` uses Anthropic's FREE ``/v1/messages/count_tokens``
    endpoint — the provider's own tokenizer, never tiktoken, so an input estimate is
    exact rather than approximately right for the wrong model family.
    """

    http: HttpPost
    api_key: str
    base_url: str = "https://api.anthropic.com"
    version: str = "2023-06-01"

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": self.version,
            "content-type": "application/json",
        }

    def count_input_tokens(self, *, model: str, text: str) -> int:
        """Exact input-token count from the provider's own counter (free endpoint)."""
        payload = self.http.post(
            f"{self.base_url}/v1/messages/count_tokens",
            self._headers(),
            {"model": model, "messages": [{"role": "user", "content": text}]},
        )
        if not isinstance(payload, dict):
            raise ProviderCallError("count_tokens: expected an object response")
        tokens = cast("dict[str, object]", payload).get("input_tokens")
        if not isinstance(tokens, int):
            raise ProviderCallError("count_tokens: response carries no input_tokens")
        return tokens

    def sample_output_tokens(self, *, model: str, text: str) -> int:
        """Run ONE case and report its measured output length (sample-first estimate)."""
        payload = self.http.post(
            f"{self.base_url}/v1/messages",
            self._headers(),
            {
                "model": model,
                "max_tokens": _SAMPLE_MAX_TOKENS,
                "messages": [{"role": "user", "content": text}],
            },
        )
        return _usage_output_tokens(payload)

    def complete(self, *, model: str, prompt: str) -> str:
        """Run one candidate case, returning its text (the graded prediction)."""
        payload = self.http.post(
            f"{self.base_url}/v1/messages",
            self._headers(),
            {
                "model": model,
                "max_tokens": _SAMPLE_MAX_TOKENS,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        return _text_from_anthropic(payload)

    def grade(self, *, prediction: str, reference: str, rubric: str) -> float:
        """Score ``prediction`` against ``reference`` in [0, 1].

        The judge is asked for a bare number and given a tiny token budget: a grader
        that writes prose costs money and adds no signal. An unparseable reply scores
        0.0 rather than raising — a judge that cannot answer is evidence AGAINST
        parity, and failing the whole funnel on one bad grade would be worse.
        """
        instruction = (
            f"{rubric}\n\n"
            "Score how well the CANDIDATE matches the REFERENCE, from 0.0 to 1.0.\n"
            "Reply with only the number.\n\n"
            f"REFERENCE:\n{reference}\n\nCANDIDATE:\n{prediction}\n"
        )
        try:
            payload = self.http.post(
                f"{self.base_url}/v1/messages",
                self._headers(),
                {
                    "model": self.judge_model,
                    "max_tokens": _JUDGE_MAX_TOKENS,
                    "messages": [{"role": "user", "content": instruction}],
                },
            )
            raw = _text_from_anthropic(payload).strip()
            return max(0.0, min(1.0, float(raw.split()[0])))
        except (ProviderCallError, ValueError, IndexError):
            _LOG.warning("valuemaxx eval: judge returned an unusable score; treating as 0.0")
            return 0.0

    @property
    def judge_model(self) -> str:
        """The grading model — small and cheap on purpose; grading is not the product."""
        return "claude-haiku-4-5"


# Jev is a System One model: it returns typed decisions, never text. A noul answer IS
# a calibrated probability, which is exactly the [0, 1] the judge seam already wants.
_JEV_BASE_URL = "https://api.typesafe.ai"
_JEV_MODEL = "jev-latest"
_JEV_QUESTION = "holds"


def _noul_from_system_one(payload: object) -> float:
    """Pull the single noul probability out of a System One response.

    Anything else — no answers block, a missing question id, or an answer of the
    wrong type — means the request and the response disagree about what was asked.
    That is not a low score, it is an unusable one, and the caller turns it into
    evidence against a switch rather than guessing a number.
    """
    if not isinstance(payload, dict):
        raise ProviderCallError(f"jev: expected an object response, got {type(payload)}")
    answers = cast("dict[str, object]", payload).get("answers")
    if not isinstance(answers, dict):
        raise ProviderCallError("jev: response has no answers block")
    answer = cast("dict[str, object]", answers).get(_JEV_QUESTION)
    if not isinstance(answer, dict):
        raise ProviderCallError(f"jev: response has no {_JEV_QUESTION!r} answer")
    typed = cast("dict[str, object]", answer)
    if typed.get("type") != "noul":
        raise ProviderCallError(f"jev: expected a noul answer, got {typed.get('type')!r}")
    value = typed.get("noul")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ProviderCallError("jev: noul answer carries no numeric probability")
    return float(value)


@dataclass(frozen=True, slots=True)
class JevEvalProvider:
    """A judge backed by a System One model (TypeSafe Jev).

    This implements :class:`~valuemaxx.core.context.LlmJudge` and nothing else, on
    purpose. :class:`AnthropicEvalProvider` is a judge AND a tokenizer AND a candidate
    runner because one Anthropic endpoint does all three. Jev does exactly one of
    them: it cannot generate text, so it can never stand in for a candidate, and it
    reports only its own input tokens, so it can never price one. Leaving those
    methods off makes the wrong wiring a type error instead of a silent empty
    candidate that reads as a model regression.

    The score it returns is a calibrated probability rather than a number a language
    model wrote down, so the funnel's existing parity cutoff keeps its meaning. The
    ``directional`` cap in §8.2 still applies unchanged: a calibrated judge is a
    better judge, not a human label, and nothing here may promote it.
    """

    http: HttpPost
    api_key: str
    base_url: str = _JEV_BASE_URL

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def grade(self, *, prediction: str, reference: str, rubric: str) -> float:
        """Return P(the candidate holds the outcome), as the model's own probability.

        An unusable answer scores 0.0 rather than raising, matching
        :meth:`AnthropicEvalProvider.grade`: a judge that cannot answer is evidence
        AGAINST parity, and failing the whole funnel on one bad grade would be worse.
        """
        body: dict[str, object] = {
            "model": _JEV_MODEL,
            "state": {"reference_output": reference, "candidate_output": prediction},
            "questions": {
                _JEV_QUESTION: {
                    "type": "noul",
                    "instructions": (
                        f"{rubric}\n\n"
                        "Does candidate_output accomplish the same thing as "
                        "reference_output, judged against the rubric above?"
                    ),
                    "criteria": {
                        "true": "Same result achieved; wording and formatting may differ",
                        "false": "A different result, a refusal, or a materially worse answer",
                    },
                }
            },
        }
        try:
            payload = self.http.post(f"{self.base_url}/v1/systemone", self._headers(), body)
            return max(0.0, min(1.0, _noul_from_system_one(payload)))
        except ProviderCallError:
            _LOG.warning("valuemaxx eval: jev returned an unusable answer; treating as 0.0")
            return 0.0


@dataclass(frozen=True, slots=True)
class StructuralReconstructibilityValidator:
    """The default §8.2 gate: delegate to the structural task-type rule.

    A deployment can override per task family by supplying its own implementation;
    this one is the honest default — only classification / extraction / deterministic
    resolution reconstruct their outcome from output alone.
    """

    def is_outcome_reconstructible_from_output(self, task_type: TaskType) -> bool:
        return is_reconstructible_task(task_type)


class UrllibHttpPost:
    """A stdlib :class:`HttpPost` — no new dependency for a handful of eval calls."""

    def __init__(self, *, timeout_seconds: float = 60.0) -> None:
        self._timeout = timeout_seconds

    def post(self, url: str, headers: Mapping[str, str], body: Mapping[str, object]) -> object:
        """POST JSON via urllib; raises :class:`ProviderCallError` on a transport failure."""
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode(),
            headers={**dict(headers)},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode()[:200]
            raise ProviderCallError(f"provider returned {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderCallError(f"provider call failed: {exc}") from exc


__all__ = [
    "AnthropicEvalProvider",
    "HttpPost",
    "JevEvalProvider",
    "ProviderCallError",
    "ProviderCandidateRunnerFactory",
    "StructuralReconstructibilityValidator",
    "UrllibHttpPost",
]
