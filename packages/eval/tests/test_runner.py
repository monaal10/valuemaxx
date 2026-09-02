"""Running a customer's eval command once per arm, and reporting what happened."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    CustomerEvalJob,
    EvalBaseUrlEnv,
    EvalJobArm,
    EvalNotEvaluatedReason,
    EvalOutputFormat,
    EvalRunnerSpec,
)
from valuemaxx.eval.runner import (
    LaunchResult,
    arm_base_url,
    run_eval_job,
    verify_arms_served,
)

_TENANT = TenantId(uuid4())
_GATEWAY = "https://gw.valuemaxx.dev"
_TOKEN = "jt_a1b2"


def _job() -> CustomerEvalJob:
    return CustomerEvalJob(
        tenant_id=_TENANT,
        job_id="job_1",
        experiment_id="exp_1",
        call_site_id="cs_1",
        arms=(
            EvalJobArm(variant="incumbent", config_identity="a" * 64),
            EvalJobArm(variant="candidate", config_identity="b" * 64),
        ),
        gateway_url=_GATEWAY,
        result_url="https://api.valuemaxx.dev/v1/eval-runs/job_1",
        deadline=datetime(2026, 8, 31, 12, 40, tzinfo=UTC),
    )


def _spec() -> EvalRunnerSpec:
    return EvalRunnerSpec(
        command=("bun", "run", "eval"),
        output_path="out.json",
        output_format=EvalOutputFormat.PROMPTFOO,
        base_urls=(EvalBaseUrlEnv(env_var="OPENAI_BASE_URL", provider="openai"),),
        timeout_seconds=1800,
    )


def _promptfoo(*passed: bool) -> str:
    rows = [
        {
            "testIdx": index,
            "success": ok,
            "testCase": {"description": f"c{index}"},
            "gradingResult": {
                "pass": ok,
                "componentResults": [{"pass": ok, "assertion": {"type": "contains"}}],
            },
        }
        for index, ok in enumerate(passed)
    ]
    return json.dumps({"results": {"results": rows}})


@dataclass
class _Recorder:
    """A launcher that records what it was asked to run and replays canned results."""

    results: dict[str, LaunchResult]
    calls: list[tuple[tuple[str, ...], dict[str, str]]]

    def __call__(
        self, *, command: tuple[str, ...], env: dict[str, str], timeout_seconds: int
    ) -> LaunchResult:
        del timeout_seconds
        self.calls.append((command, env))
        return self.results[env["OPENAI_BASE_URL"]]

    @classmethod
    def of(cls, incumbent: LaunchResult, candidate: LaunchResult) -> _Recorder:
        return cls(
            results={
                arm_base_url(_GATEWAY, _TOKEN, "incumbent", "openai"): incumbent,
                arm_base_url(_GATEWAY, _TOKEN, "candidate", "openai"): candidate,
            },
            calls=[],
        )


def _ok(body: str) -> LaunchResult:
    return LaunchResult(exit_code=0, output=body, timed_out=False)


def test_the_arm_and_the_provider_route_both_ride_in_the_base_url() -> None:
    """The SDK appends its own /v1/... suffix, so the provider route must precede it.

    Without it the request arrives as /x/<token>/<variant>/v1/messages, which matches no
    provider route. A real run against vibechk 404'd on exactly this.
    """
    assert (
        arm_base_url(_GATEWAY, _TOKEN, "candidate", "anthropic")
        == f"{_GATEWAY}/x/{_TOKEN}/candidate/anthropic"
    )
    # A trailing slash on the configured gateway must not double up.
    assert (
        arm_base_url(f"{_GATEWAY}/", _TOKEN, "candidate", "openai")
        == f"{_GATEWAY}/x/{_TOKEN}/candidate/openai"
    )


def test_the_customers_command_runs_once_per_arm_unchanged() -> None:
    """Nothing about their command differs between arms - only the base URL does."""
    launcher = _Recorder.of(_ok(_promptfoo(True, True)), _ok(_promptfoo(True, True)))
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)

    assert [call[0] for call in launcher.calls] == [("bun", "run", "eval"), ("bun", "run", "eval")]
    assert [call[1]["OPENAI_BASE_URL"] for call in launcher.calls] == [
        arm_base_url(_GATEWAY, _TOKEN, "incumbent", "openai"),
        arm_base_url(_GATEWAY, _TOKEN, "candidate", "openai"),
    ]
    assert result.decided is True
    assert {arm.variant for arm in result.arms} == {"incumbent", "candidate"}


def test_a_nonzero_exit_is_a_non_result_not_a_failing_candidate() -> None:
    """A broken runner must never read as 'the cheaper model broke it'."""
    launcher = _Recorder.of(
        _ok(_promptfoo(True)), LaunchResult(exit_code=1, output=None, timed_out=False)
    )
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert result.decided is False
    assert result.not_evaluated is EvalNotEvaluatedReason.DISPATCH_FAILED
    assert result.arms == ()


def test_a_timeout_says_it_timed_out() -> None:
    launcher = _Recorder.of(
        _ok(_promptfoo(True)), LaunchResult(exit_code=124, output=None, timed_out=True)
    )
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert result.not_evaluated is EvalNotEvaluatedReason.TIMED_OUT


def test_output_we_cannot_read_is_reported_as_such() -> None:
    launcher = _Recorder.of(_ok(_promptfoo(True)), _ok("{not json"))
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert result.not_evaluated is EvalNotEvaluatedReason.UNSUPPORTED_FORMAT


def test_a_partly_red_suite_is_still_a_valid_control() -> None:
    """Both arms hit the same broken fixture, so pairing cancels it. Compare the rates."""
    launcher = _Recorder.of(_ok(_promptfoo(True, False, True)), _ok(_promptfoo(True, False, False)))
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert result.decided is True
    assert len(result.paired_case_ids) == 3


def test_a_suite_that_passes_nothing_on_the_incumbent_cannot_judge() -> None:
    """Zero passes means the suite does not run against their CURRENT config."""
    launcher = _Recorder.of(_ok(_promptfoo(False, False)), _ok(_promptfoo(True, True)))
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert result.decided is False
    assert result.not_evaluated is EvalNotEvaluatedReason.INCUMBENT_SUITE_RED


def test_arms_sharing_no_case_decide_nothing() -> None:
    launcher = _Recorder.of(
        _ok(
            json.dumps(
                {
                    "results": {
                        "results": [
                            {"testIdx": 0, "success": True, "testCase": {"description": "a"}}
                        ]
                    }
                }
            )
        ),
        _ok(
            json.dumps(
                {
                    "results": {
                        "results": [
                            {"testIdx": 0, "success": True, "testCase": {"description": "b"}}
                        ]
                    }
                }
            )
        ),
    )
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert result.not_evaluated is EvalNotEvaluatedReason.NO_PAIRED_CASES


def test_the_harness_cache_is_switched_off_for_every_arm() -> None:
    """A cached second arm replays the first arm's responses: a guaranteed false parity.

    promptfoo keys its cache on the provider config it can SEE, and the model swap
    happens at the gateway where it cannot. Found by an actual run against vibechk,
    which reported both arms fully cached and in perfect agreement.
    """
    launcher = _Recorder.of(_ok(_promptfoo(True)), _ok(_promptfoo(True)))
    run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert [call[1]["PROMPTFOO_CACHE_ENABLED"] for call in launcher.calls] == ["false", "false"]


def test_an_arm_that_served_no_requests_did_not_run() -> None:
    """The general guard against a false parity, for harnesses we cannot know about.

    We switch off promptfoo's cache because we know its name. A bespoke harness with
    its own cache, or one that ignored the base-url variable entirely, would return two
    perfect-looking arms that never called the candidate. The gateway settles it: it
    counts what each arm actually served, and zero means the arm never ran.
    """
    launcher = _Recorder.of(_ok(_promptfoo(True, True)), _ok(_promptfoo(True, True)))
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)

    checked = verify_arms_served(result, served_counts={"incumbent": 8, "candidate": 0})
    assert checked.decided is False
    assert checked.not_evaluated is EvalNotEvaluatedReason.ARM_UNSERVED
    assert checked.arms == ()


def test_arms_that_all_served_requests_pass_through_untouched() -> None:
    launcher = _Recorder.of(_ok(_promptfoo(True, True)), _ok(_promptfoo(True, True)))
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    assert verify_arms_served(result, served_counts={"incumbent": 8, "candidate": 8}) == result


def test_an_already_unevaluated_run_keeps_its_original_reason() -> None:
    """The first reason is the true one; ARM_UNSERVED must not overwrite a timeout."""
    launcher = _Recorder.of(
        _ok(_promptfoo(True)), LaunchResult(exit_code=124, output=None, timed_out=True)
    )
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    checked = verify_arms_served(result, served_counts={})
    assert checked.not_evaluated is EvalNotEvaluatedReason.TIMED_OUT


def test_a_missing_count_is_treated_as_zero_not_as_permission() -> None:
    """Absent evidence that an arm ran is not evidence that it ran."""
    launcher = _Recorder.of(_ok(_promptfoo(True, True)), _ok(_promptfoo(True, True)))
    result = run_eval_job(_job(), spec=_spec(), job_token=_TOKEN, launch=launcher)
    checked = verify_arms_served(result, served_counts={"incumbent": 8})
    assert checked.not_evaluated is EvalNotEvaluatedReason.ARM_UNSERVED
