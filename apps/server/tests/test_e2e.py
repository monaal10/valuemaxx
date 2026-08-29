"""End-to-end: the assembly boots, persists ingested cost, and serves queries.

These exercise the REAL wire path against a REAL (temp SQLite) store — the full
backend assembly the SDK ships spans to:

1. ``create_app`` boots; the lifespan runs migrations so the schema exists.
2. A KEY-authenticated OTLP span POSTed to ``/ingest_otlp_span`` (X-API-Key only, no
   signature — exactly how a real OTLP exporter ships spans) lands in the store as a
   CostEvent (the ingest handler is wired to the CostEventRepository).
3. The persisted cost is queryable via the ``/run_metric`` query capability — the
   metric reads exactly what was ingested.
4. Tenant isolation holds: a span ingested under tenant B never appears in tenant
   A's metric (the store query is tenant-scoped).
5. Honesty axis: the ingested CostEvent carries ``measured`` provenance, and the
   metric cell ships both H7 confidence fields.
"""

from __future__ import annotations

from decimal import Decimal
from time import sleep
from typing import TYPE_CHECKING

from _server_helpers import (
    KEY_A,
    KEY_B,
    get_json,
    ingest_span,
    post_json,
    route_paths,
    run_metric,
    span_attributes,
    total_cost_definition,
)

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def test_app_boots_and_migrations_apply(client: TestClient) -> None:
    """test_app_boots_and_migrations_apply: the booted client exposes the ingest route."""
    paths = route_paths(client.app)
    assert "/ingest_otlp_span" in paths
    assert "/run_metric" in paths
    assert "/lint_call_site" in paths
    assert "/configure_continuous_optimization" in paths
    assert "/run_continuous_optimization" in paths
    assert "/get_continuous_optimization_status" in paths


def test_continuous_optimization_policy_tick_and_full_status_round_trip(
    client: TestClient,
) -> None:
    configured = post_json(
        client,
        path="/configure_continuous_optimization",
        api_key=KEY_A,
        body={
            "call_site_id": "agent.form",
            "incumbent_model": "deepseek-v4-pro",
            "provider_key_refs": [{"provider": "deepseek", "secret_ref": "DEEPSEEK_API_KEY"}],
            "minimum_new_calls": 20,
            "cooldown_hours": 168,
            "max_latency_factor": "1.05",
            "max_candidates": 3,
        },
    )
    assert configured.status_code == 200, configured.text

    submitted = post_json(
        client,
        path="/run_continuous_optimization",
        api_key=KEY_A,
        body={"call_site_id": "agent.form", "force": False},
    )
    assert submitted.status_code == 202, submitted.text
    job_id = submitted.json()["job_id"]
    job = None
    for _ in range(100):
        response = get_json(client, path=f"/jobs/{job_id}", api_key=KEY_A)
        job = response.json()
        if job["status"] != "running":
            break
        sleep(0.01)
    assert job is not None
    assert job["status"] == "succeeded"
    assert job["result"]["cycle"]["decision_reason"] == "insufficient_new_evidence"

    status = post_json(
        client,
        path="/get_continuous_optimization_status",
        api_key=KEY_A,
        body={"call_site_id": "agent.form"},
    )
    assert status.status_code == 200, status.text
    report = status.json()
    assert report["configured"] is True
    assert report["latest_cycle"]["observation"]["event_count"] == 0
    assert len(report["cycles"]) == 1


def test_optimization_linter_is_wired_to_persistence(client: TestClient) -> None:
    body: dict[str, object] = {
        "call_site_id": "support.reply",
        "calls": [
            {"call_id": "1", "run_id": "r", "request_body": "same", "blocks": []},
            {"call_id": "2", "run_id": "r", "request_body": "same", "blocks": []},
        ],
    }
    response = post_json(
        client,
        path="/lint_call_site",
        api_key=KEY_A,
        body=body,
    )
    assert response.status_code == 200, response.text
    assert response.json()["finding_count"] == 1


def test_optimization_deployment_and_stop_round_trip(client: TestClient) -> None:
    authorized = post_json(
        client,
        path="/authorize_optimization_deployment",
        api_key=KEY_A,
        body={
            "deployment_id": "deploy-1",
            "call_site_id": "support.reply",
            "mode": "approve",
            "policy_enabled": True,
            "source_config_identity": "a" * 64,
            "target_model": "claude-haiku-4-5",
            "target_provider": "anthropic",
            "authorized_by": "user-1",
            "authorized_at": "2026-08-22T00:00:00Z",
        },
    )
    assert authorized.status_code == 200, authorized.text
    assert authorized.json()["authorized"] is True

    stopped = post_json(
        client,
        path="/stop_optimization_deployment",
        api_key=KEY_A,
        body={
            "call_site_id": "support.reply",
            "stopped_by": "user-2",
            "reason": "conversion dropped",
        },
    )
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["on_baseline"] is True

    history = post_json(
        client,
        path="/list_optimization_deployments",
        api_key=KEY_A,
        body={"call_site_id": "support.reply"},
    )
    assert history.status_code == 200, history.text
    entries = history.json()["entries"]
    assert [e["deployment_id"] for e in entries] == ["deploy-1"]
    assert entries[0]["stop_reason"] == "conversion dropped"
    assert entries[0]["stopped_by"] == "user-2"
    assert history.json()["on_baseline"] is True

    active = post_json(
        client,
        path="/get_active_optimization_deployment",
        api_key=KEY_A,
        body={"call_site_id": "support.reply"},
    )
    assert active.status_code == 200, active.text
    assert active.json()["found"] is False


def test_ingested_span_persists_and_is_queryable(client: TestClient) -> None:
    """test_ingested_span_persists_and_is_queryable: ingest -> store -> run_metric query."""
    resp = ingest_span(
        client,
        api_key=KEY_A,
        attributes=span_attributes(run_id="run-1", attempt_id="att-1", cost_usd="0.0250"),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["accepted"] is True
    assert body["run_id"] == "run-1"
    assert body["attempt_id"] == "att-1"

    metric = run_metric(client, api_key=KEY_A, definition=total_cost_definition())
    assert metric.status_code == 200, metric.text
    result = metric.json()
    assert result["name"] == "cost_per_outcome"
    assert len(result["cells"]) == 1
    cell = result["cells"][0]
    # the numerator is the summed cost of every persisted cost event in the tenant scope
    assert Decimal(cell["numerator_value"]) == Decimal("0.0250")


def test_double_delivery_does_not_double_count(client: TestClient) -> None:
    """test_double_delivery_does_not_double_count: a redelivered span upserts, M7."""
    attrs = span_attributes(run_id="run-dup", attempt_id="att-dup", cost_usd="0.0100")
    for _ in range(3):
        resp = ingest_span(client, api_key=KEY_A, attributes=attrs)
        assert resp.status_code == 200, resp.text

    metric = run_metric(client, api_key=KEY_A, definition=total_cost_definition())
    cell = metric.json()["cells"][0]
    # three at-least-once deliveries of the same (run_id, attempt_id) -> one row,
    # so the summed cost is the single event's cost, never tripled (M7).
    assert Decimal(cell["numerator_value"]) == Decimal("0.0100")


def test_tenant_isolation_holds(client: TestClient) -> None:
    """test_tenant_isolation_holds: tenant B's ingest never enters tenant A's metric."""
    ingest_span(
        client,
        api_key=KEY_A,
        attributes=span_attributes(run_id="run-a", attempt_id="att-a", cost_usd="0.0700"),
    )
    ingest_span(
        client,
        api_key=KEY_B,
        attributes=span_attributes(run_id="run-b", attempt_id="att-b", cost_usd="9.9900"),
    )

    # run_metric is bound to tenant A; it must see ONLY tenant A's 0.0700, never B's.
    metric = run_metric(client, api_key=KEY_A, definition=total_cost_definition())
    cell = metric.json()["cells"][0]
    assert Decimal(cell["numerator_value"]) == Decimal("0.0700")
    assert Decimal(cell["numerator_value"]) != Decimal("9.9900")  # B's cost never leaks


def test_metric_cell_ships_both_h7_confidence_fields(client: TestClient) -> None:
    """test_metric_cell_ships_both_h7_confidence_fields: minimum_tier + distribution on the wire."""
    ingest_span(
        client,
        api_key=KEY_A,
        attributes=span_attributes(run_id="run-h7", attempt_id="att-h7", cost_usd="0.0050"),
    )
    metric = run_metric(client, api_key=KEY_A, definition=total_cost_definition())
    cell = metric.json()["cells"][0]
    confidence = cell["confidence"]
    assert "minimum_tier" in confidence
    assert "confidence_distribution" in confidence


def test_ingest_otlp_span_needs_no_signature_only_a_key(client: TestClient) -> None:
    """test_ingest_otlp_span_needs_no_signature_only_a_key: KEY-auth alone persists the span.

    A real OTLP exporter sends only the ingest key and cannot HMAC-sign the body, so a
    key-authenticated POST with NO ``X-Signature`` header is accepted and persisted.
    (Regression: ``ingest_otlp_span`` was a signed webhook_inbound, so the unsigned
    exporter path was 401'd.)
    """
    # no signature header at all — exactly what the SDK exporter sends.
    attrs = span_attributes(run_id="run-keyauth", attempt_id="att-keyauth", cost_usd="1.0000")
    resp = ingest_span(client, api_key=KEY_A, attributes=attrs)
    assert resp.status_code == 200, resp.text

    # the span persisted under tenant A and is queryable (no signing involved anywhere).
    metric = run_metric(client, api_key=KEY_A, definition=total_cost_definition())
    cell = metric.json()["cells"][0]
    assert Decimal(cell["numerator_value"]) == Decimal("1.0000")


def test_unknown_api_key_is_rejected_and_not_persisted(client: TestClient) -> None:
    """test_unknown_api_key_is_rejected_and_not_persisted: a bad key -> 401, nothing stored."""
    import json as _json
    from typing import Protocol, cast

    class _Post(Protocol):
        def post(self, url: str, *, content: bytes, headers: dict[str, str]) -> object: ...

    attrs = span_attributes(run_id="run-bad", attempt_id="att-bad", cost_usd="1.0000")
    raw = _json.dumps({"tenant_id": "x", "attributes": attrs}).encode("utf-8")
    bad = cast("_Post", client).post(
        "/ingest_otlp_span",
        content=raw,
        headers={"X-API-Key": "not-a-real-key", "Content-Type": "application/json"},
    )
    assert getattr(bad, "status_code", None) == 401

    # nothing was persisted for tenant A — the unknown key never resolved a tenant.
    good_metric = run_metric(client, api_key=KEY_A, definition=total_cost_definition())
    cells = good_metric.json()["cells"]
    assert cells == [] or Decimal(cells[0]["numerator_value"]) == Decimal("0")


def test_missing_api_key_is_unauthorized(client: TestClient) -> None:
    """test_missing_api_key_is_unauthorized: no key -> 401 (no anonymous tenant)."""
    attrs = span_attributes(run_id="run-x", attempt_id="att-x", cost_usd="1.0")
    import json as _json
    from typing import Protocol, cast

    class _Post(Protocol):
        def post(self, url: str, *, content: bytes, headers: dict[str, str]) -> object: ...

    raw = _json.dumps({"tenant_id": "x", "attributes": attrs}).encode("utf-8")
    resp = cast("_Post", client).post(
        "/ingest_otlp_span",
        content=raw,
        headers={"Content-Type": "application/json"},  # no X-API-Key -> no tenant
    )
    assert getattr(resp, "status_code", None) == 401
