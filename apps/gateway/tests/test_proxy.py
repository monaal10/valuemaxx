"""The proxy itself — three invariants, in priority order.

1. **Never break the caller.** Any failure in our own logic falls back to a plain
   passthrough with capture disabled. Losing a span is acceptable; losing a
   customer's request is not.
2. **Never change the request.** ``x-vmx-*`` headers are stripped and everything
   else is forwarded verbatim. The provider sees exactly what the host wrote.
3. **Never delay the response.** Bytes reach the client as they arrive; capture
   runs on the same pass and reporting happens after the response is complete.

Most of these tests are about failure, because the failure behaviour is the
product promise. A gateway that captures beautifully and drops one request in a
thousand is worse than no gateway at all.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Protocol, cast

import pytest
from fastapi.testclient import TestClient
from valuemaxx.gateway.app import Capture, build_gateway
from valuemaxx.gateway.report import Posted

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping

    import httpx


class _Client(Protocol):
    def post(
        self, url: str, *, content: bytes | None = ..., headers: dict[str, str] | None = ...
    ) -> httpx.Response: ...
    def get(self, url: str) -> httpx.Response: ...
    def put(
        self, url: str, *, content: bytes | str | None = ..., headers: dict[str, str] | None = ...
    ) -> httpx.Response: ...
    def delete(self, url: str, *, headers: dict[str, str] | None = ...) -> httpx.Response: ...


class _Upstream:
    """A stand-in provider. Records what it was sent, replies with what the test wants."""

    def __init__(
        self,
        *,
        status: int = 200,
        chunks: tuple[bytes, ...] = (b'{"usage":{"prompt_tokens":10,"completion_tokens":4}}',),
        content_type: str = "application/json",
        raises: bool = False,
        content_encoding: str | None = "gzip",
    ) -> None:
        # Real providers compress: the client we forward through advertises gzip
        # even after we strip the caller's own accept-encoding.
        self.content_encoding = content_encoding
        self.status = status
        self.chunks = chunks
        self.content_type = content_type
        self.raises = raises
        self.calls = 0
        self.seen_url: str | None = None
        self.seen_headers: dict[str, str] = {}
        self.seen_body: bytes = b""

    async def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes
    ) -> tuple[int, dict[str, str], AsyncIterator[bytes]]:
        self.calls += 1
        if self.raises:
            raise RuntimeError("upstream exploded")
        self.seen_url = url
        self.seen_headers = dict(headers)
        self.seen_body = body

        async def stream() -> AsyncIterator[bytes]:
            for chunk in self.chunks:
                yield chunk

        headers = {"content-type": self.content_type}
        if self.content_encoding is not None:
            headers["content-encoding"] = self.content_encoding
        return self.status, headers, stream()


class _Reports:
    """Collects the spans and outcomes the gateway tried to deliver."""

    def __init__(self, *, raises: bool = False, replies: tuple[Posted, ...] = ()) -> None:
        self.raises = raises
        self.calls = 0
        # The last reply repeats, so a test scripting one failure does not have to
        # enumerate every retry.
        self._replies = replies or (Posted(status=200),)
        self.posts: list[tuple[str, dict[str, object]]] = []

    async def __call__(self, url: str, headers: Mapping[str, str], body: bytes) -> Posted:
        self.calls += 1
        if self.raises:
            raise RuntimeError("backend exploded")
        self.posts.append((url, json.loads(body) if body else {}))
        return self._replies[min(self.calls - 1, len(self._replies) - 1)]

    def spans(self) -> list[dict[str, object]]:
        return [b for url, b in self.posts if url.endswith("/ingest_otlp_span")]

    def outcomes(self) -> list[dict[str, object]]:
        return [b for url, b in self.posts if url.endswith("/outcome")]

    def attrs(self, index: int = 0) -> dict[str, object]:
        return cast("dict[str, object]", self.spans()[index]["attributes"])


def _client(upstream: _Upstream, reports: _Reports) -> _Client:
    app = build_gateway(
        backend="https://api.test",
        send_upstream=upstream,
        send_report=reports,
        mint_id=lambda: "run_minted",
        now_ms=lambda: 1_000,
    )
    return cast("_Client", TestClient(app))


_KEYED = {"x-vmx-key": "vmx_a", "x-vmx-run-id": "order_1"}


# ---- invariant 3: the response is untouched ---------------------------------------


def test_the_response_body_reaches_the_client_byte_for_byte() -> None:
    up = _Upstream(chunks=(b'{"a":', b'1,"usage":{"prompt_tokens":5}}'))
    response = _client(up, _Reports()).post("/openai/v1/chat/completions", content=b"{}")

    assert response.content == b'{"a":1,"usage":{"prompt_tokens":5}}'


def test_the_upstream_status_is_preserved() -> None:
    up = _Upstream(status=429, chunks=(b'{"error":"rate limited"}',))
    response = _client(up, _Reports()).post("/openai/v1/chat", content=b"{}")

    assert response.status_code == 429
    assert response.content == b'{"error":"rate limited"}'


# ---- invariant 2: the request is untouched ----------------------------------------


def test_vmx_headers_never_reach_the_provider() -> None:
    up = _Upstream()
    _client(up, _Reports()).post(
        "/openai/v1/chat",
        content=b"{}",
        headers={**_KEYED, "authorization": "Bearer sk-provider", "x-vmx-agent": "bot"},
    )

    assert not any(k.lower().startswith("x-vmx-") for k in up.seen_headers)
    # The provider's own credential passes through untouched.
    assert up.seen_headers.get("authorization") == "Bearer sk-provider"


def test_the_path_and_body_are_forwarded_verbatim() -> None:
    up = _Upstream()
    _client(up, _Reports()).post("/anthropic/v1/messages", content=b'{"model":"claude"}')

    assert up.seen_url == "https://api.anthropic.com/v1/messages"
    assert up.seen_body == b'{"model":"claude"}'


# ---- capture ----------------------------------------------------------------------


def test_a_non_streaming_response_is_captured() -> None:
    up = _Upstream(
        chunks=(
            b'{"model":"gpt-5.5","usage":{"prompt_tokens":100,'
            b'"completion_tokens":20,"prompt_tokens_details":{"cached_tokens":40}}}',
        )
    )
    reports = _Reports()
    _client(up, reports).post("/openai/v1/chat", content=b"{}", headers=_KEYED)

    attrs = reports.attrs()
    assert attrs["ai_margin.run_id"] == "order_1"
    assert attrs["gen_ai.usage.input_tokens"] == 100
    assert attrs["ai_margin.usage.cache_read_tokens"] == 40
    assert attrs["gen_ai.usage.output_tokens"] == 20


def test_a_streaming_response_is_captured_from_its_frames() -> None:
    up = _Upstream(
        content_type="text/event-stream",
        chunks=(
            b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n',
            b'data: {"usage":{"prompt_tokens":80,"completion_tokens":12}}\n\n',
            b"data: [DONE]\n\n",
        ),
    )
    reports = _Reports()
    _client(up, reports).post(
        "/openai/v1/chat",
        content=b'{"stream":true,"stream_options":{"include_usage":true}}',
        headers=_KEYED,
    )

    attrs = reports.attrs()
    assert attrs["gen_ai.usage.output_tokens"] == 12
    assert attrs["ai_margin.is_streaming"] is True
    assert attrs["ai_margin.partial_recovered"] is False


def test_a_provider_error_still_becomes_an_attempt() -> None:
    """Errors omit usage. If they vanished, the error-rate signal would only ever
    see successful traffic — which is the one thing it must not do."""
    up = _Upstream(status=500, chunks=(b'{"error":"upstream is unwell"}',))
    reports = _Reports()
    _client(up, reports).post("/openai/v1/chat", content=b"{}", headers=_KEYED)

    attrs = reports.attrs()
    assert attrs["ai_margin.http_status"] == 500
    assert attrs["gen_ai.usage.output_tokens"] == 0
    # Zero tokens plus partial says usage was unavailable; it does not claim a
    # confident zero.
    assert attrs["ai_margin.partial_recovered"] is True


def test_latency_is_measured_to_the_last_byte() -> None:
    """Timing a 30s generation to its headers would report ~200ms and make every
    streaming model look equally fast."""
    up = _Upstream()
    reports = _Reports()
    _client(up, reports).post("/openai/v1/chat", content=b"{}", headers=_KEYED)

    assert "ai_margin.latency_ms" in reports.attrs()


# ---- no key -----------------------------------------------------------------------


def test_without_a_key_the_request_flows_and_nothing_is_captured() -> None:
    """A legitimate way to try the gateway before signing up."""
    up = _Upstream()
    reports = _Reports()
    response = _client(up, reports).post("/openai/v1/chat", content=b"{}")

    assert response.status_code == 200
    assert reports.posts == []


# ---- echoes -----------------------------------------------------------------------


def test_a_minted_run_id_is_echoed_so_the_host_can_stamp_it_outward() -> None:
    response = _client(_Upstream(), _Reports()).post(
        "/openai/v1/chat", content=b"{}", headers={"x-vmx-key": "vmx_a"}
    )

    assert response.headers["x-vmx-run-id"] == "run_minted"


def test_a_supplied_run_id_is_not_echoed_back() -> None:
    response = _client(_Upstream(), _Reports()).post(
        "/openai/v1/chat", content=b"{}", headers=_KEYED
    )

    assert "x-vmx-run-id" not in response.headers


def test_an_assigned_variant_is_echoed_so_the_host_can_serve_that_arm() -> None:
    response = _client(_Upstream(), _Reports()).post(
        "/openai/v1/chat",
        content=b"{}",
        headers={**_KEYED, "x-vmx-experiment": "exp", "x-vmx-variants": "a,b"},
    )

    assert response.headers["x-vmx-variant"] in {"a", "b"}


# ---- outcomes ---------------------------------------------------------------------


def test_an_outcome_header_records_an_outcome_on_success() -> None:
    reports = _Reports()
    _client(_Upstream(), reports).post(
        "/openai/v1/chat", content=b"{}", headers={**_KEYED, "x-vmx-outcome": "reply_sent"}
    )

    assert reports.outcomes()[0]["name"] == "reply_sent"


def test_a_failed_call_records_no_outcome() -> None:
    """A failed request is not an outcome. Recording one inflates the denominator
    with work that did not happen, making every unit look cheaper than it is."""
    reports = _Reports()
    _client(_Upstream(status=500), reports).post(
        "/openai/v1/chat", content=b"{}", headers={**_KEYED, "x-vmx-outcome": "reply_sent"}
    )

    assert reports.outcomes() == []


# ---- invariant 1: never break the caller ------------------------------------------


def test_a_backend_outage_does_not_affect_the_response() -> None:
    """The whole fail-open promise in one test."""
    up = _Upstream()
    response = _client(up, _Reports(raises=True)).post(
        "/openai/v1/chat", content=b"{}", headers=_KEYED
    )

    assert response.status_code == 200
    assert b"usage" in response.content


def test_an_unparseable_response_body_does_not_affect_the_response() -> None:
    up = _Upstream(chunks=(b"this is not json at all",))
    reports = _Reports()
    response = _client(up, reports).post("/openai/v1/chat", content=b"{}", headers=_KEYED)

    assert response.status_code == 200
    assert response.content == b"this is not json at all"


# ---- routing ----------------------------------------------------------------------


def test_healthz_needs_no_credentials() -> None:
    assert _client(_Upstream(), _Reports()).get("/healthz").status_code == 200


def test_an_unknown_provider_prefix_is_a_clear_404() -> None:
    response = _client(_Upstream(), _Reports()).post("/nope/v1/chat", content=b"{}")

    assert response.status_code == 404
    assert "openai" in response.text  # names the routes that do exist


@pytest.mark.parametrize(
    ("prefix", "host"),
    [
        ("openai", "https://api.openai.com"),
        ("anthropic", "https://api.anthropic.com"),
        ("gemini", "https://generativelanguage.googleapis.com"),
        ("deepseek", "https://api.deepseek.com"),
        ("openrouter", "https://openrouter.ai/api"),
    ],
)
def test_every_provider_route_points_at_its_own_upstream(prefix: str, host: str) -> None:
    up = _Upstream()
    _client(up, _Reports()).post(f"/{prefix}/v1/chat", content=b"{}")

    assert up.seen_url == f"{host}/v1/chat"


def test_the_query_string_survives_the_hop() -> None:
    """Dropping it silently downgraded strict mode once already."""
    up = _Upstream()
    _client(up, _Reports()).post("/gemini/v1/models?alt=sse", content=b"{}")

    assert up.seen_url is not None
    assert up.seen_url.endswith("?alt=sse")


# ---- the disconnect path ----------------------------------------------------------
#
# A client hanging up mid-stream cannot be provoked through TestClient, so the
# accumulator's behaviour under cancellation is exercised directly. This is the
# path that produces most real partial_recovered spans in production, so leaving
# it untested because it is awkward to reach through HTTP would be the wrong call.


def _capture(is_stream: bool = True) -> Capture:
    from valuemaxx.gateway.headers import read_intent

    return Capture(
        intent=read_intent({"x-vmx-key": "vmx_a"}, mint_id=lambda: "run_1"),
        provider="openai",
        model="gpt-5.5",
        is_stream=is_stream,
        include_usage=True,
        status=200,
        started_ms=0,
    )


def test_a_disconnect_recovers_partial_usage_rather_than_nothing() -> None:
    cap = _capture()
    cap.feed(b'data: {"usage":{"prompt_tokens":90,"completion_tokens":7}}\n\n')
    cap.mark_cancelled()

    observation, _cost, _latency = cap.finish(lambda: 500)
    assert observation.tokens.output == 7
    assert observation.partial_recovered is True


def test_a_disconnect_before_any_usage_reports_partial_not_zero() -> None:
    cap = _capture()
    cap.feed(b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n')
    cap.mark_cancelled()

    observation, _cost, _latency = cap.finish(lambda: 500)
    assert observation.partial_recovered is True
    assert observation.tokens.output == 0


def test_disabling_capture_stops_it_feeding_without_raising() -> None:
    cap = _capture()
    cap.disable()
    cap.feed(b'data: {"usage":{"completion_tokens":99}}\n\n')

    assert cap.enabled is False


def test_latency_is_the_elapsed_time_to_the_last_byte() -> None:
    cap = _capture(is_stream=False)
    cap.feed(b'{"usage":{"prompt_tokens":1,"completion_tokens":1}}')

    _obs, _cost, latency = cap.finish(lambda: 1_234)
    assert latency == 1_234


# ---- the outcome floor ------------------------------------------------------------
#
# Most outcomes ride the request that produced them via `x-vmx-outcome`. A host
# whose "done" moment has no adjacent LLM call — a webhook, a human clicking
# approve, a nightly settlement job — posts here instead. It is routed through the
# gateway so a host configures ONE base URL rather than also learning the backend's
# address.
#
# Unlike span reporting, this one is synchronous: the caller is waiting on the
# answer, so the backend's status and body come straight back.


def test_an_outcome_post_without_a_key_is_rejected_before_any_backend_call() -> None:
    reports = _Reports()
    response = _client(_Upstream(), reports).post("/v1/outcome", content=b'{"name":"paid"}')

    assert response.status_code == 401
    assert response.json()["error"] == "missing_key"
    # Nothing was forwarded: with no key there is no tenant to attribute it to.
    assert reports.posts == []


def test_an_outcome_is_forwarded_to_the_backend_with_the_key() -> None:
    reports = _Reports()
    _client(_Upstream(), reports).post(
        "/v1/outcome",
        content=b'{"name":"ticket_resolved","run_id":"order_1"}',
        headers={"x-vmx-key": "vmx_a"},
    )

    url, body = reports.posts[0]
    assert url == "https://api.test/outcome"
    assert body == {"name": "ticket_resolved", "run_id": "order_1"}


def test_the_outcome_query_string_survives_the_hop() -> None:
    """`?strict=true` selects the contract. Dropping it silently downgraded strict
    mode to permissive once — found live, not in review."""
    reports = _Reports()
    _client(_Upstream(), reports).post(
        "/v1/outcome?strict=true",
        content=b"{}",
        headers={"x-vmx-key": "vmx_a"},
    )

    assert reports.posts[0][0] == "https://api.test/outcome?strict=true"


def test_the_backend_status_and_body_reach_the_caller() -> None:
    """The caller is waiting on this one, so it is not fire-and-forget: a rejected
    outcome must say so rather than reporting a cheerful 200."""
    reports = _Reports(replies=(Posted(status=422, body=b'{"error":"unknown_outcome"}'),))
    response = _client(_Upstream(), reports).post(
        "/v1/outcome", content=b"{}", headers={"x-vmx-key": "vmx_a"}
    )

    assert response.status_code == 422
    assert response.json()["error"] == "unknown_outcome"


def test_a_transient_failure_is_retried() -> None:
    reports = _Reports(replies=(Posted(status=503), Posted(status=200, body=b'{"ok":true}')))
    response = _client(_Upstream(), reports).post(
        "/v1/outcome", content=b"{}", headers={"x-vmx-key": "vmx_a"}
    )

    assert response.status_code == 200
    assert reports.calls == 2


def test_a_rejected_payload_is_not_retried() -> None:
    """Retrying a wrong payload three times just delays the same rejection while
    holding the caller's connection open."""
    reports = _Reports(replies=(Posted(status=400, body=b'{"error":"bad"}'),))
    response = _client(_Upstream(), reports).post(
        "/v1/outcome", content=b"{}", headers={"x-vmx-key": "vmx_a"}
    )

    assert response.status_code == 400
    assert reports.calls == 1


def test_a_backend_that_never_answers_becomes_an_explicit_503() -> None:
    reports = _Reports(raises=True)
    response = _client(_Upstream(), reports).post(
        "/v1/outcome", content=b"{}", headers={"x-vmx-key": "vmx_a"}
    )

    assert response.status_code == 503
    assert response.json()["error"] == "telemetry_unavailable"


# ---- invariant 1, at the top level ------------------------------------------------


def test_a_bug_in_our_own_logic_costs_the_span_and_not_the_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The last line of defence. If reading the headers throws — a malformed value
    we failed to anticipate, a bug we shipped — the request still completes; only
    capture is lost.

    Note what is NOT done: the request is not re-sent. The reference TypeScript
    gateway retries the whole path on any failure, but by then the first attempt
    may already have reached the provider, so a bug in our code would bill the
    customer twice for one call. The upstream is contacted exactly once, always."""
    from valuemaxx.gateway import app as app_module

    def _explode(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("a bug we have not written yet")

    monkeypatch.setattr(app_module, "read_intent", _explode)
    up = _Upstream(chunks=(b'{"ok":true}',))
    reports = _Reports()
    response = _client(up, reports).post(
        "/openai/v1/chat", content=b'{"model":"gpt-5.5"}', headers=_KEYED
    )

    # The span is the thing that was lost — which proves the failure path ran at
    # all, rather than the monkeypatch having quietly done nothing.
    assert reports.spans() == []

    assert response.status_code == 200
    assert response.content == b'{"ok":true}'
    # Exactly one upstream call. A re-send here would double-bill the caller.
    assert up.calls == 1
    # The provider still saw the host's request, unchanged.
    assert up.seen_body == b'{"model":"gpt-5.5"}'


# ---- compression ------------------------------------------------------------------
#
# The gateway strips `accept-encoding` on the way UP so it can read the body to
# count tokens. But the HTTP client it forwards through adds its own, so the
# provider compresses anyway — and the client transparently DECODES what it
# yields. Copying the upstream `content-encoding` header onto that already-decoded
# body tells the caller to gunzip plain JSON.
#
# Every real SDK accepts gzip, so every real call failed:
#
#     Decompression error: ZlibError
#     AI_APICallError: Failed to process successful response
#
# Not one synthetic test caught it, because the fake providers in this file never
# compressed anything. It took pointing a real application at the gateway.


def test_a_content_encoding_header_is_not_forwarded() -> None:
    """The body we yield is already decoded, so announcing an encoding on it is a
    promise the bytes do not keep."""
    up = _Upstream(chunks=(b'{"ok":true}',))
    up.content_type = "application/json"
    response = _client(up, _Reports()).post("/openai/v1/chat", content=b"{}")

    assert "content-encoding" not in {k.lower() for k in response.headers}


def test_the_body_still_arrives_intact() -> None:
    up = _Upstream(chunks=(b'{"ok":', b"true}"))
    response = _client(up, _Reports()).post("/openai/v1/chat", content=b"{}")

    assert response.content == b'{"ok":true}'


# ---- the one exception to invariant 2: an experiment arm ---------------------------

_ARM_POLICY = json.dumps(
    {
        "experimentId": "exp_1",
        "jobToken": "jt_a1b2",
        "provider": "anthropic",
        "callSiteId": "cs_filter_content",
        "sourceModel": "claude-opus-4-6",
        "arms": [
            {"variant": "incumbent", "patch": {}},
            {"variant": "candidate", "patch": {"model": "claude-haiku-4-5-20251001"}},
        ],
    }
)


def _arm_client(upstream: _Upstream, *, enforcement: bool = True) -> _Client:
    app = build_gateway(
        backend="https://api.test",
        send_upstream=upstream,
        send_report=_Reports(),
        mint_id=lambda: "run_minted",
        now_ms=lambda: 1_000,
        experiment_policy=_ARM_POLICY,
        enforcement_enabled=enforcement,
    )
    return cast("_Client", TestClient(app))


def _messages(model: str = "claude-opus-4-6") -> bytes:
    return json.dumps({"model": model, "max_tokens": 256, "messages": []}).encode()


def test_an_arm_address_still_reaches_the_providers_real_path() -> None:
    upstream = _Upstream()
    _arm_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages", content=_messages(), headers=_KEYED
    )
    assert upstream.seen_url == "https://api.anthropic.com/v1/messages"


def test_the_candidate_arm_is_served_the_candidate_model() -> None:
    upstream = _Upstream()
    _arm_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages", content=_messages(), headers=_KEYED
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-haiku-4-5-20251001"


def test_the_incumbent_arm_is_served_the_hosts_own_model() -> None:
    upstream = _Upstream()
    _arm_client(upstream).post(
        "/x/jt_a1b2/incumbent/anthropic/v1/messages", content=_messages(), headers=_KEYED
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-opus-4-6"


def test_the_suites_own_rubric_grader_keeps_its_pinned_model() -> None:
    """Both calls come from the same SDK and the same base URL. Only one is under test."""
    upstream = _Upstream()
    _arm_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages("claude-sonnet-4-6"),
        headers=_KEYED,
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-sonnet-4-6"


def test_ordinary_traffic_is_forwarded_byte_for_byte() -> None:
    """Invariant 2 still holds for every request that did not address an arm."""
    upstream = _Upstream()
    body = _messages()
    _arm_client(upstream).post("/anthropic/v1/messages", content=body, headers=_KEYED)
    assert upstream.seen_body == body


def test_the_kill_switch_stops_the_rewrite() -> None:
    upstream = _Upstream()
    _arm_client(upstream, enforcement=False).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages", content=_messages(), headers=_KEYED
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-opus-4-6"


def test_the_hosts_bypass_header_beats_an_arm() -> None:
    upstream = _Upstream()
    _arm_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers={**_KEYED, "x-vmx-bypass": "1"},
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-opus-4-6"


# ------------------------------------------------- publishing a policy at runtime


def _control_client(upstream: _Upstream, *, key: str = "ck_secret") -> _Client:
    app = build_gateway(
        backend="https://api.test",
        send_upstream=upstream,
        send_report=_Reports(),
        mint_id=lambda: "run_minted",
        now_ms=lambda: 1_000,
        experiment_policy=None,
        enforcement_enabled=True,
        control_key=key,
    )
    return cast("_Client", TestClient(app))


def test_the_policy_route_does_not_exist_without_a_control_key() -> None:
    """Not mounted, rather than mounted and refusing. An endpoint that can change what
    a proxy forwards should not exist on a deployment that never intended one."""
    response = _arm_client(_Upstream()).put("/v1/experiment_policy", content=_ARM_POLICY)
    # The catch-all proxy route claims it instead, so it is anything but a 200/403.
    assert response.status_code != 200


def test_a_published_policy_starts_serving_its_arms() -> None:
    """The whole point: a gateway that was a pure proxy can be told about an
    experiment while it runs, without a redeploy."""
    upstream = _Upstream()
    client = _control_client(upstream)

    accepted = client.put(
        "/v1/experiment_policy",
        content=_ARM_POLICY,
        headers={"x-valuemaxx-control-key": "ck_secret"},
    )
    assert accepted.status_code == 200

    client.post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_KEYED,
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-haiku-4-5-20251001"


def test_the_wrong_control_key_changes_nothing() -> None:
    upstream = _Upstream()
    client = _control_client(upstream)
    refused = client.put(
        "/v1/experiment_policy", content=_ARM_POLICY, headers={"x-valuemaxx-control-key": "wrong"}
    )
    assert refused.status_code == 403

    client.post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_KEYED,
    )
    # Still the incumbent: nothing was published, so nothing is rewritten.
    assert json.loads(upstream.seen_body)["model"] == "claude-opus-4-6"


def test_a_missing_control_key_header_is_refused() -> None:
    assert (
        _control_client(_Upstream()).put("/v1/experiment_policy", content=_ARM_POLICY).status_code
        == 403
    )


def test_a_malformed_policy_is_refused_rather_than_stored() -> None:
    """Storing one unchecked would silently turn the gateway into a pure proxy, and
    every arm would quietly serve the incumbent — a false parity arriving through the
    control plane, which is exactly the failure this product exists to prevent."""
    upstream = _Upstream()
    client = _control_client(upstream)
    client.put(
        "/v1/experiment_policy",
        content=_ARM_POLICY,
        headers={"x-valuemaxx-control-key": "ck_secret"},
    )
    rejected = client.put(
        "/v1/experiment_policy",
        content='{"experimentId": "exp_1"}',
        headers={"x-valuemaxx-control-key": "ck_secret"},
    )
    assert rejected.status_code == 400

    # The good policy is still in force.
    client.post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_KEYED,
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-haiku-4-5-20251001"


def test_deleting_the_policy_reverts_to_the_configured_one() -> None:
    """A published policy is for one experiment. Clearing it must return the gateway to
    what it was deployed with, not to nothing."""
    upstream = _Upstream()
    client = _control_client(upstream)
    client.put(
        "/v1/experiment_policy",
        content=_ARM_POLICY,
        headers={"x-valuemaxx-control-key": "ck_secret"},
    )
    cleared = client.delete(
        "/v1/experiment_policy", headers={"x-valuemaxx-control-key": "ck_secret"}
    )
    assert cleared.status_code == 200

    client.post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_KEYED,
    )
    assert json.loads(upstream.seen_body)["model"] == "claude-opus-4-6"


# ------------------------------------------------- attaching the customer's own key


_KEYED_POLICY = json.dumps(
    {
        "experimentId": "exp_1",
        "jobToken": "jt_a1b2",
        "provider": "anthropic",
        "callSiteId": "cs_filter_content",
        "sourceModel": "claude-opus-4-6",
        "providerKey": "sk-ant-customer-key",
        "arms": [
            {"variant": "incumbent", "patch": {}},
            {"variant": "candidate", "patch": {"model": "claude-haiku-4-5-20251001"}},
        ],
    }
)


def _keyed_client(upstream: _Upstream) -> _Client:
    app = build_gateway(
        backend="https://api.test",
        send_upstream=upstream,
        send_report=_Reports(),
        mint_id=lambda: "run_minted",
        now_ms=lambda: 1_000,
        experiment_policy=_KEYED_POLICY,
        enforcement_enabled=True,
    )
    return cast("_Client", TestClient(app))


def _unkeyed_headers() -> dict[str, str]:
    """What a sandbox sends: a valuemaxx ingest key and no provider credential."""
    return {"x-vmx-key": "vmx_a", "x-vmx-run-id": "order_1"}


def test_an_arm_request_is_given_the_customers_key() -> None:
    """The whole point: a sandbox holds no credentials, so the gateway attaches one."""
    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_unkeyed_headers(),
    )
    assert upstream.seen_headers.get("x-api-key") == "sk-ant-customer-key"


def test_a_request_that_addressed_no_arm_gets_nothing() -> None:
    """Ordinary proxied traffic is untouched. Attaching a key to it would put an
    experiment's credential on calls the experiment has nothing to do with."""
    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/anthropic/v1/messages", content=_messages(), headers=_unkeyed_headers()
    )
    assert "x-api-key" not in {k.lower() for k in upstream.seen_headers}


def test_a_wrong_job_token_is_given_nothing() -> None:
    """THE important guard. The token proves this request belongs to the experiment the
    key was published for; without it a guessed path is handed a customer's key."""
    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/x/jt_GUESSED/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_unkeyed_headers(),
    )
    assert "x-api-key" not in {k.lower() for k in upstream.seen_headers}


def test_a_key_is_never_sent_to_a_different_provider() -> None:
    """A key for one provider handed to another is a credential disclosed to a party
    that was never meant to see it."""
    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/x/jt_a1b2/candidate/openai/v1/chat/completions",
        content=_messages(),
        headers=_unkeyed_headers(),
    )
    assert "authorization" not in {k.lower() for k in upstream.seen_headers}


def test_a_caller_who_sent_their_own_credential_keeps_it() -> None:
    """They are paying. Silently replacing their key would move the bill and the rate
    limit somewhere they did not choose."""
    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers={**_unkeyed_headers(), "x-api-key": "sk-ant-their-own"},
    )
    assert upstream.seen_headers.get("x-api-key") == "sk-ant-their-own"


def test_a_policy_without_a_key_attaches_nothing() -> None:
    """Every deployment that is not running a hosted eval behaves exactly as before."""
    upstream = _Upstream()
    _arm_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_unkeyed_headers(),
    )
    assert "x-api-key" not in {k.lower() for k in upstream.seen_headers}


def test_the_incumbent_arm_is_also_given_the_key() -> None:
    """Both arms run in the same credential-less sandbox, so both need it."""
    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/x/jt_a1b2/incumbent/anthropic/v1/messages",
        content=_messages(),
        headers=_unkeyed_headers(),
    )
    assert upstream.seen_headers.get("x-api-key") == "sk-ant-customer-key"


def test_no_key_is_attached_when_enforcement_is_off() -> None:
    """THE one that costs money. Without enforcement the gateway will not rewrite the
    model, so both arms serve the incumbent — attaching a key anyway would buy a full
    experiment's worth of provider calls to produce a flawless parity that means
    nothing. Caught on the live gateway, where enforcement was off and both arms came
    back as the incumbent while authenticating fine."""
    upstream = _Upstream()
    app = build_gateway(
        backend="https://api.test",
        send_upstream=upstream,
        send_report=_Reports(),
        mint_id=lambda: "run_minted",
        now_ms=lambda: 1_000,
        experiment_policy=_KEYED_POLICY,
        enforcement_enabled=False,
    )
    cast("_Client", TestClient(app)).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers=_unkeyed_headers(),
    )
    assert "x-api-key" not in {k.lower() for k in upstream.seen_headers}


def test_the_managed_placeholder_is_swapped_for_the_real_key() -> None:
    """A sandbox sends the placeholder because most SDKs refuse to make a request with
    no key set at all — promptfoo said "Missing ANTHROPIC_API_KEY" and never called, so
    there was nothing for the gateway to fix. The placeholder gets the request made;
    this swap makes it authenticate."""
    from valuemaxx.core import MANAGED_PROVIDER_KEY

    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers={**_unkeyed_headers(), "x-api-key": MANAGED_PROVIDER_KEY},
    )
    assert upstream.seen_headers.get("x-api-key") == "sk-ant-customer-key"


def test_an_unreplaced_placeholder_never_reaches_the_provider() -> None:
    """It authenticates nothing. Forwarding it turns a clear "no key configured" into a
    provider auth error the customer reads as their own key being broken."""
    from valuemaxx.core import MANAGED_PROVIDER_KEY

    upstream = _Upstream()
    # No policy at all, so nothing is injected and the placeholder stands alone.
    _client(upstream, _Reports()).post(
        "/anthropic/v1/messages",
        content=_messages(),
        headers={**_unkeyed_headers(), "x-api-key": MANAGED_PROVIDER_KEY},
    )
    assert "x-api-key" not in {k.lower() for k in upstream.seen_headers}


def test_a_real_key_is_still_never_replaced_by_the_swap() -> None:
    """The placeholder is recognised exactly. Anything else is the caller's own key and
    they are paying for it."""
    upstream = _Upstream()
    _keyed_client(upstream).post(
        "/x/jt_a1b2/candidate/anthropic/v1/messages",
        content=_messages(),
        headers={**_unkeyed_headers(), "x-api-key": "sk-ant-their-own"},
    )
    assert upstream.seen_headers.get("x-api-key") == "sk-ant-their-own"
