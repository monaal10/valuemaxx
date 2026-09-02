"""`POST /start_eval_run` — the one route whose caller has no API key, by design."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from _api_helpers import post
from fastapi.testclient import TestClient
from valuemaxx.api.app import build_app
from valuemaxx.capabilities import Registry
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    CustomerEvalJob,
    EvalBaseUrlEnv,
    EvalJobArm,
    EvalOutputFormat,
    EvalRunnerSpec,
    EvalRunPayload,
)
from valuemaxx.eval.capabilities import RecordEvalRunOutput
from valuemaxx.eval.errors import EvalRunUnavailableError

_NOW = datetime(2026, 8, 31, 12, 0, tzinfo=UTC)


def _payload() -> EvalRunPayload:
    return EvalRunPayload(
        job=CustomerEvalJob(
            tenant_id=TenantId(uuid4()),
            job_id="job_1",
            experiment_id="exp_1",
            call_site_id="cs_1",
            arms=(
                EvalJobArm(variant="incumbent", config_identity="a" * 64),
                EvalJobArm(variant="candidate", config_identity="b" * 64),
            ),
            gateway_url="https://gw.valuemaxx.dev",
            result_url="https://api.valuemaxx.dev/record_eval_run",
            deadline=_NOW + timedelta(minutes=45),
        ),
        spec=EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=1800,
        ),
        job_token="jt_a1b2",
    )


class _Starter:
    def __init__(self, *, deny: bool = False) -> None:
        self.deny = deny
        self.seen: list[tuple[str, str]] = []

    def start(self, *, tenant_id: object, call_site_id: str, experiment_id: str) -> EvalRunPayload:
        del tenant_id
        self.seen.append((call_site_id, experiment_id))
        if self.deny:
            raise EvalRunUnavailableError("no eval binding for this repository")
        return _payload()


def _client(starter: _Starter | None) -> TestClient:
    app = build_app(
        Registry(),
        api_keys={"key-a": "11111111-1111-1111-1111-111111111111"},
        webhook_secret=b"secret",
        dashboard=False,
        eval_run_starter=starter,
    )
    return TestClient(app)


def test_an_authenticated_runner_gets_its_job() -> None:
    """A sandbox executor is ours; a CI runner presents the key its owner gave it."""
    starter = _Starter()
    response = post(
        _client(starter),
        "/start_eval_run",
        json={"call_site_id": "cs_1", "experiment_id": "exp_1"},
        headers={"x-api-key": "key-a"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["spec"]["command"] == ["bun", "run", "eval"]
    assert body["job_token"] == "jt_a1b2"
    assert starter.seen == [("cs_1", "exp_1")]


def test_every_refusal_looks_the_same() -> None:
    """A caller must not learn whether an experiment exists by reading the error."""
    response = post(
        _client(_Starter(deny=True)),
        "/start_eval_run",
        json={"call_site_id": "cs_1", "experiment_id": "exp_1"},
        headers={"x-api-key": "key-a"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "not authorized for this run"


def test_a_request_missing_a_required_field_is_rejected_before_any_lookup() -> None:
    starter = _Starter()
    for body in ({"experiment_id": "exp_1"}, {"call_site_id": "cs_1"}, {}):
        assert (
            post(
                _client(starter), "/start_eval_run", json=body, headers={"x-api-key": "key-a"}
            ).status_code
            == 422
        )
    assert starter.seen == []


def test_a_deployment_that_never_wired_eval_running_404s_rather_than_500s() -> None:
    """A 404 is honest about an unmounted feature; a 500 reads as our outage."""
    response = post(
        _client(None),
        "/start_eval_run",
        json={"call_site_id": "c", "experiment_id": "e"},
        headers={"x-api-key": "key-a"},
    )
    assert response.status_code == 404


class _Reporter:
    def __init__(self, *, deny: bool = False) -> None:
        self.deny = deny
        self.seen: list[str] = []

    def report(self, *, job_token: str, payload: object) -> RecordEvalRunOutput:
        del payload
        self.seen.append(job_token)
        if self.deny:
            raise EvalRunUnavailableError("unknown or already-reported job")
        return RecordEvalRunOutput(
            decided=True,
            not_evaluated=None,
            arms_verified=False,
            paired_cases=4,
            incumbent_pass_rate="0.75",
            candidate_pass_rate="0.75",
            label_source="customer_eval",
            grade="directional",
        )


def _result_client(reporter: _Reporter | None) -> TestClient:
    app = build_app(
        Registry(),
        api_keys={},
        webhook_secret=b"secret",
        dashboard=False,
        eval_result_reporter=reporter,
    )
    return TestClient(app)


def test_a_run_is_reported_with_its_job_token_and_no_api_key() -> None:
    """The other end of the loop: the runner has a job token and nothing else."""
    reporter = _Reporter()
    response = post(
        _result_client(reporter),
        "/record_eval_run",
        json={"arms": []},
        headers={"authorization": "Bearer jt_a1b2"},
    )
    assert response.status_code == 200
    assert response.json()["grade"] == "directional"
    assert reporter.seen == ["jt_a1b2"]


def test_a_report_without_a_token_is_refused_before_anything_is_read() -> None:
    reporter = _Reporter()
    assert post(_result_client(reporter), "/record_eval_run", json={}).status_code == 401
    assert reporter.seen == []


def test_an_unknown_or_already_reported_job_gets_the_same_refusal() -> None:
    """A second result would silently overwrite the first comparison."""
    response = post(
        _result_client(_Reporter(deny=True)),
        "/record_eval_run",
        json={},
        headers={"authorization": "Bearer jt_a1b2"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "not authorized for this run"
