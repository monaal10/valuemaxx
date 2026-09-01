"""`POST /start_eval_run` — the one route whose caller has no API key, by design."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from _api_helpers import get, post
from fastapi.testclient import TestClient
from valuemaxx.api.app import build_app
from valuemaxx.capabilities import Registry
from valuemaxx.core.eval import (
    CustomerEvalJob,
    EvalBaseUrlEnv,
    EvalJobArm,
    EvalOutputFormat,
    EvalRunnerSpec,
    EvalRunPayload,
)
from valuemaxx.core.ids import TenantId
from valuemaxx.eval.capabilities import RecordEvalRunOutput
from valuemaxx.eval.dispatch_auth import EvalDispatchDeniedError
from valuemaxx.eval.github_setup import GithubInstallNotOwnedError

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
            gateway_url="https://gw.valuemaxx.com",
            result_url="https://api.valuemaxx.com/record_eval_run",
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

    def start(self, *, oidc: str, experiment_id: str) -> EvalRunPayload:
        self.seen.append((oidc, experiment_id))
        if self.deny:
            raise EvalDispatchDeniedError("no eval binding for this repository")
        return _payload()


def _client(starter: _Starter | None) -> TestClient:
    app = build_app(
        Registry(),
        api_keys={},
        webhook_secret=b"secret",
        dashboard=False,
        eval_run_starter=starter,
    )
    return TestClient(app)


def test_a_verified_workflow_gets_its_job_without_any_api_key() -> None:
    """The whole point: a long-lived credential in their repo is what OIDC avoids."""
    starter = _Starter()
    response = post(
        _client(starter), "/start_eval_run", json={"oidc": "jwt", "experiment_id": "exp_1"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["spec"]["command"] == ["bun", "run", "eval"]
    assert body["job_token"] == "jt_a1b2"
    assert starter.seen == [("jwt", "exp_1")]


def test_every_refusal_looks_the_same() -> None:
    """A caller must not learn whether an experiment exists by reading the error."""
    response = post(
        _client(_Starter(deny=True)),
        "/start_eval_run",
        json={"oidc": "jwt", "experiment_id": "exp_1"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "not authorized for this run"


def test_a_request_missing_its_token_is_rejected_before_anything_is_looked_up() -> None:
    starter = _Starter()
    for body in ({"experiment_id": "exp_1"}, {"oidc": "jwt"}, {}):
        assert post(_client(starter), "/start_eval_run", json=body).status_code == 422
    assert starter.seen == []


def test_a_deployment_that_never_wired_eval_running_404s_rather_than_500s() -> None:
    """A 404 is honest about an unmounted feature; a 500 reads as our outage."""
    response = post(_client(None), "/start_eval_run", json={"oidc": "j", "experiment_id": "e"})
    assert response.status_code == 404


class _Reporter:
    def __init__(self, *, deny: bool = False) -> None:
        self.deny = deny
        self.seen: list[str] = []

    def report(self, *, job_token: str, payload: object) -> RecordEvalRunOutput:
        del payload
        self.seen.append(job_token)
        if self.deny:
            raise EvalDispatchDeniedError("unknown or already-reported job")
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


# ---- the GitHub installation webhook -----------------------------------------------

_GH_SECRET = b"gh-webhook-secret"


class _Linker:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def record(self, event: str) -> dict[str, object]:
        self.seen.append(event)
        return {"accepted": True, "repositories": ["acme/app"]}


def _gh_client(linker: _Linker | None, *, secret: bytes | None = _GH_SECRET) -> TestClient:
    app = build_app(
        Registry(),
        api_keys={},
        webhook_secret=b"secret",
        dashboard=False,
        github_webhook_secret=secret,
    )
    app.state.github_install_linker = linker
    return TestClient(app)


def _signed(body: bytes, secret: bytes = _GH_SECRET) -> str:
    return "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()


def test_a_correctly_signed_installation_delivery_is_recorded() -> None:
    """GitHub has no API key and never will; the signature is the authentication."""
    linker = _Linker()
    body = json.dumps({"installation": {"id": 77}}).encode()
    response = post(
        _gh_client(linker),
        "/v1/github/installation",
        content=body,
        headers={
            "content-type": "application/json",
            "x-hub-signature-256": _signed(body),
            "x-github-event": "installation",
        },
    )
    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert linker.seen == [body.decode()]


def test_a_forged_signature_is_rejected_before_the_body_is_read() -> None:
    linker = _Linker()
    body = json.dumps({"installation": {"id": 77}}).encode()
    response = post(
        _gh_client(linker),
        "/v1/github/installation",
        content=body,
        headers={
            "content-type": "application/json",
            "x-hub-signature-256": _signed(body, b"wrong-secret"),
            "x-github-event": "installation",
        },
    )
    assert response.status_code == 401
    assert linker.seen == []


def test_a_tampered_body_no_longer_matches_its_signature() -> None:
    """Verifying the RAW bytes is what makes this true; a reparse would not."""
    linker = _Linker()
    original = json.dumps({"installation": {"id": 77}}).encode()
    tampered = json.dumps({"installation": {"id": 99}}).encode()
    response = post(
        _gh_client(linker),
        "/v1/github/installation",
        content=tampered,
        headers={
            "content-type": "application/json",
            "x-hub-signature-256": _signed(original),
            "x-github-event": "installation",
        },
    )
    assert response.status_code == 401
    assert linker.seen == []


def test_an_unrelated_event_is_acknowledged_rather_than_refused() -> None:
    """GitHub retries anything without a 2xx, and a 4xx on `ping` reads as broken."""
    linker = _Linker()
    body = b"{}"
    response = post(
        _gh_client(linker),
        "/v1/github/installation",
        content=body,
        headers={
            "content-type": "application/json",
            "x-hub-signature-256": _signed(body),
            "x-github-event": "ping",
        },
    )
    assert response.status_code == 200
    assert response.json()["reason"] == "event_ignored"
    assert linker.seen == []


def test_without_a_secret_the_webhook_is_not_mounted_at_all() -> None:
    """An empty secret would verify every forged signature equally well."""
    body = b"{}"
    response = post(
        _gh_client(_Linker(), secret=None),
        "/v1/github/installation",
        content=body,
        headers={"content-type": "application/json", "x-hub-signature-256": _signed(body)},
    )
    assert response.status_code == 404


# ---- the setup redirect --------------------------------------------------------------


class _SetupLinker:
    def __init__(self, *, owned: bool = True) -> None:
        self.owned = owned
        self.calls: list[tuple[str, str]] = []

    def link(self, *, tenant_id: object, installation_id: str, code: str) -> list[str]:
        del tenant_id
        self.calls.append((installation_id, code))
        if not self.owned:
            raise GithubInstallNotOwnedError("not one of this user's installations")
        return ["acme/app"]


def _setup_client(linker: _SetupLinker | None) -> TestClient:
    app = build_app(
        Registry(),
        api_keys={"key-a": "11111111-1111-1111-1111-111111111111"},
        webhook_secret=b"secret",
        dashboard=False,
        github_console_path="/settings",
    )
    app.state.github_setup_linker = linker
    return TestClient(app)


def test_a_signed_in_user_linking_their_own_installation_is_recorded() -> None:
    linker = _SetupLinker()
    response = get(
        _setup_client(linker),
        "/v1/github/setup?installation_id=77&code=abc",
        headers={"x-api-key": "key-a"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/settings?github=linked"
    assert linker.calls == [("77", "abc")]


def test_linking_someone_elses_installation_is_refused() -> None:
    """The reason this route needs user-to-server auth at all."""
    linker = _SetupLinker(owned=False)
    response = get(
        _setup_client(linker),
        "/v1/github/setup?installation_id=77&code=abc",
        headers={"x-api-key": "key-a"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/settings?github=not_yours"


def test_without_a_code_nothing_is_linked() -> None:
    """The id alone is unauthenticated; linking on it is the hole this route closes."""
    linker = _SetupLinker()
    response = get(
        _setup_client(linker),
        "/v1/github/setup?installation_id=77",
        headers={"x-api-key": "key-a"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/settings?github=missing_code"
    assert linker.calls == []


def test_an_anonymous_visitor_cannot_link_anything() -> None:
    """The tenant comes from the session, so there is no workspace to link to."""
    linker = _SetupLinker()
    response = get(
        _setup_client(linker),
        "/v1/github/setup?installation_id=77&code=abc",
        follow_redirects=False,
    )
    assert response.status_code == 401
    assert linker.calls == []
