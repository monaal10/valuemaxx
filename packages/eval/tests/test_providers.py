"""The production eval seams — driven through a fake HTTP post, so no tokens are spent.

Until these existed the funnel had only test stubs for its three protocols, so
``run_eval_funnel`` could not run anywhere. What matters here is not that an HTTP call
is made but that the honesty properties hold: the provider's OWN token counts are used
(never a local re-tokenization), a judge that cannot answer scores against parity
rather than crashing the run, and a score is clamped to [0, 1] so a confused grader
cannot manufacture super-parity.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest
from valuemaxx.core.context import LlmJudge, ProviderClient
from valuemaxx.eval.providers import (
    AnthropicEvalProvider,
    JevEvalProvider,
    ProviderCallError,
    ProviderCandidateRunnerFactory,
    StructuralReconstructibilityValidator,
)
from valuemaxx.eval.types import TaskType

if TYPE_CHECKING:
    from collections.abc import Mapping


class FakePost:
    """An injected HTTP seam returning canned bodies; records what was sent."""

    def __init__(self, *responses: object) -> None:
        self._responses = list(responses)
        self.sent: list[Mapping[str, object]] = []

    def post(self, url: str, headers: Mapping[str, str], body: Mapping[str, object]) -> object:
        del url, headers
        self.sent.append(body)
        return self._responses.pop(0) if self._responses else {}


def _provider(*responses: object) -> tuple[AnthropicEvalProvider, FakePost]:
    http = FakePost(*responses)
    return AnthropicEvalProvider(http=http, api_key="test-key"), http


def test_count_input_tokens_uses_the_providers_own_counter() -> None:
    provider, http = _provider({"input_tokens": 1234})
    assert provider.count_input_tokens(model="claude-haiku-4-5", text="hello") == 1234
    # The free count_tokens endpoint, not a local tokenizer that would be wrong for
    # any model family it was not built for.
    assert http.sent[0]["model"] == "claude-haiku-4-5"


def test_sample_output_tokens_reads_the_usage_block() -> None:
    provider, _ = _provider({"content": [], "usage": {"output_tokens": 77}})
    assert provider.sample_output_tokens(model="claude-haiku-4-5", text="x") == 77


def test_missing_usage_is_an_error_not_a_zero() -> None:
    """A silent 0 would read as 'this candidate is free' — the worst possible default."""
    provider, _ = _provider({"content": []})
    with pytest.raises(ProviderCallError):
        provider.sample_output_tokens(model="claude-haiku-4-5", text="x")


def test_complete_extracts_the_assistant_text() -> None:
    provider, _ = _provider(
        {"content": [{"type": "text", "text": "hello "}, {"type": "text", "text": "world"}]}
    )
    assert provider.complete(model="claude-haiku-4-5", prompt="hi") == "hello world"


def test_candidate_factory_runs_deepseek_with_its_native_chat_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Replay is provider-agnostic; the Anthropic judge must not own candidate calls."""
    from valuemaxx.domain import ProviderKeyRef

    monkeypatch.setenv("DEEPSEEK_EVAL_KEY", "deepseek-secret")
    http = FakePost({"choices": [{"message": {"content": '{"response":["hello"]}'}}]})
    runner = ProviderCandidateRunnerFactory(http=http).create(
        ProviderKeyRef(provider="deepseek", secret_ref="DEEPSEEK_EVAL_KEY")
    )

    assert runner.complete(model="deepseek-v4-flash", prompt="open the form") == (
        '{"response":["hello"]}'
    )
    assert http.sent[0] == {
        "model": "deepseek-v4-flash",
        "max_tokens": 512,
        "messages": [{"role": "user", "content": "open the form"}],
    }


def test_candidate_replay_retains_provider_usage_for_experiment_costing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The paid replay cannot report experiment spend after discarding usage."""
    from valuemaxx.domain import ProviderKeyRef

    monkeypatch.setenv("DEEPSEEK_EVAL_KEY", "deepseek-secret")
    http = FakePost(
        {
            "choices": [{"message": {"content": "ok"}}],
            "usage": {
                "prompt_tokens": 100,
                "prompt_cache_hit_tokens": 60,
                "completion_tokens": 20,
            },
        }
    )
    runner = ProviderCandidateRunnerFactory(http=http).create(
        ProviderKeyRef(provider="deepseek", secret_ref="DEEPSEEK_EVAL_KEY")
    )

    completion = runner.complete_with_usage(model="deepseek-v4-flash", prompt="p")

    assert completion.output == "ok"
    assert completion.tokens.input_uncached == 40
    assert completion.tokens.cache_read == 60
    assert completion.tokens.output == 20


def test_candidate_replay_preserves_the_captured_chat_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """System roles and structured-output constraints survive a model replay."""
    import json

    from valuemaxx.domain import ProviderKeyRef

    monkeypatch.setenv("DEEPSEEK_EVAL_KEY", "deepseek-secret")
    http = FakePost({"choices": [{"message": {"content": "{}"}}]})
    runner = ProviderCandidateRunnerFactory(http=http).create(
        ProviderKeyRef(provider="deepseek", secret_ref="DEEPSEEK_EVAL_KEY")
    )
    captured = json.dumps(
        {
            "model": "deepseek-v4-pro",
            "messages": [
                {"role": "system", "content": "Return a valid form operation."},
                {"role": "user", "content": "Start the form"},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
    )

    runner.complete(model="deepseek-v4-flash", prompt=captured)

    assert http.sent[0] == {
        "model": "deepseek-v4-flash",
        "messages": [
            {"role": "system", "content": "Return a valid form operation."},
            {"role": "user", "content": "Start the form"},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "stream": False,
    }


def test_anthropic_candidate_replay_preserves_system_and_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from valuemaxx.domain import ProviderKeyRef

    monkeypatch.setenv("ANTHROPIC_EVAL_KEY", "anthropic-secret")
    http = FakePost({"content": [{"type": "text", "text": "ok"}]})
    runner = ProviderCandidateRunnerFactory(http=http).create(
        ProviderKeyRef(provider="anthropic", secret_ref="ANTHROPIC_EVAL_KEY")
    )
    captured = json.dumps(
        {
            "model": "claude-opus",
            "system": "Return one valid object.",
            "messages": [{"role": "user", "content": "Start"}],
            "max_tokens": 300,
            "temperature": 0,
            "stream": True,
        }
    )

    assert runner.complete(model="claude-haiku", prompt=captured) == "ok"
    assert http.sent[0] == {
        "model": "claude-haiku",
        "system": "Return one valid object.",
        "messages": [{"role": "user", "content": "Start"}],
        "max_tokens": 300,
        "temperature": 0,
        "stream": False,
    }


def test_grade_parses_a_bare_score() -> None:
    provider, http = _provider({"content": [{"type": "text", "text": "0.85"}]})
    score = provider.grade(prediction="a", reference="b", rubric="match?")
    assert score == pytest.approx(0.85)
    # Grading is not the product: the judge gets a tiny budget on a cheap model.
    assert http.sent[0]["max_tokens"] == 16


def test_grade_clamps_out_of_range_scores() -> None:
    """A grader claiming 1.7 must not manufacture better-than-parity evidence."""
    provider, _ = _provider({"content": [{"type": "text", "text": "1.7"}]})
    assert provider.grade(prediction="a", reference="b", rubric="r") == pytest.approx(1.0)


def test_unparseable_grade_scores_against_parity_rather_than_crashing() -> None:
    """A judge that cannot answer is evidence AGAINST a switch, not a failed run."""
    provider, _ = _provider({"content": [{"type": "text", "text": "I cannot say"}]})
    assert provider.grade(prediction="a", reference="b", rubric="r") == pytest.approx(0.0)


def test_structural_validator_follows_the_task_type_rule() -> None:
    validator = StructuralReconstructibilityValidator()
    # Only deterministic task families reconstruct their outcome from output alone.
    assert validator.is_outcome_reconstructible_from_output(TaskType.CLASSIFICATION) is True
    assert validator.is_outcome_reconstructible_from_output(TaskType.OPEN_ENDED) is False


class TestJevEvalProvider:
    """The System One judge.

    The Anthropic judge returns a number a language model typed. Jev returns a
    calibrated probability: a noul IS P(the candidate holds), on the same [0, 1]
    scale the funnel already cuts at ``_PARITY_CUTOFF``. Same seam, same cutoff,
    but the number now has a defined meaning instead of being a model's opinion
    about its own opinion. That is the whole reason to prefer it.
    """

    @staticmethod
    def _jev(*responses: object) -> tuple[JevEvalProvider, FakePost]:
        http = FakePost(*responses)
        return JevEvalProvider(http=http, api_key="test-key"), http

    @staticmethod
    def _answer(noul: float) -> dict[str, object]:
        return {
            "model": "jev-1.13.0",
            "answers": {"holds": {"type": "noul", "noul": noul}},
            "usage": {"input_tokens": 100, "output_tokens": 10},
        }

    def test_grade_returns_the_calibrated_probability_itself(self) -> None:
        provider, _ = self._jev(self._answer(0.87))
        assert provider.grade(prediction="a", reference="b", rubric="match?") == pytest.approx(0.87)

    def test_grade_asks_one_noul_against_a_state_carrying_both_sides(self) -> None:
        provider, http = self._jev(self._answer(0.5))
        provider.grade(prediction="CAND", reference="REF", rubric="RUBRIC")
        body = http.sent[0]
        assert body["model"] == "jev-latest"
        questions = cast("dict[str, dict[str, object]]", body["questions"])
        assert set(questions) == {"holds"}
        holds = questions["holds"]
        assert holds["type"] == "noul"
        # The rubric is the judgement being asked for; it must reach the model.
        assert "RUBRIC" in str(holds["instructions"])
        # Both sides ride in state, named, so the question can refer to them.
        state = body["state"]
        assert "CAND" in str(state)
        assert "REF" in str(state)

    def test_grade_clamps_out_of_range_probabilities(self) -> None:
        """Defence in depth: a probability outside [0, 1] is a broken contract."""
        provider, _ = self._jev(self._answer(1.4))
        assert provider.grade(prediction="a", reference="b", rubric="r") == pytest.approx(1.0)

    def test_unusable_answer_scores_against_parity_rather_than_crashing(self) -> None:
        """Same rule the Anthropic judge follows: no answer is evidence against a switch."""
        provider, _ = self._jev({"model": "jev-1.13.0", "answers": {}, "usage": {}})
        assert provider.grade(prediction="a", reference="b", rubric="r") == pytest.approx(0.0)

    def test_a_wrong_answer_type_is_not_silently_coerced(self) -> None:
        """A choice where a noul was asked means the request drifted; do not guess."""
        provider, _ = self._jev(
            {
                "model": "jev-1.13.0",
                "answers": {"holds": {"type": "choice", "choice": "yes", "confidence": 0.9}},
                "usage": {},
            }
        )
        assert provider.grade(prediction="a", reference="b", rubric="r") == pytest.approx(0.0)

    def test_the_judge_cannot_be_used_to_generate_a_candidate(self) -> None:
        """Jev emits no text at all. Wiring it into the replay seam would silently
        produce empty candidates that then 'fail' parity — a measurement that looks
        like a model regression but is our own bug. Make it structurally impossible.
        """
        provider, _ = self._jev()
        assert not hasattr(provider, "complete")
        assert not hasattr(provider, "count_input_tokens")
        assert not hasattr(provider, "sample_output_tokens")
        assert not isinstance(provider, ProviderClient)

    def test_it_satisfies_the_llm_judge_protocol(self) -> None:
        provider, _ = self._jev()
        assert isinstance(provider, LlmJudge)
