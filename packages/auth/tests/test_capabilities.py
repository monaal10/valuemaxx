"""The issue_ingest_key capability — declaration and behaviour."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from valuemaxx.auth.capabilities import (
    IssueIngestKeyInput,
    IssueIngestKeyOutput,
    build_issue_ingest_key,
)
from valuemaxx.auth.keys import hash_ingest_key
from valuemaxx.capabilities import CapabilitySpec, Mode, Surface

if TYPE_CHECKING:
    from valuemaxx.domain.ingest_key import IngestKeyRecord

TENANT = "00000000-0000-4000-8000-000000000001"
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)


def _built() -> tuple[
    CapabilitySpec[IssueIngestKeyInput, IssueIngestKeyOutput], list[IngestKeyRecord]
]:
    written: list[IngestKeyRecord] = []
    spec = build_issue_ingest_key(
        write=written.append, now=lambda: NOW, gateway_url="https://gw.valuemaxx.dev"
    )
    return spec, written


def test_issuing_returns_a_key_and_stores_only_its_hash() -> None:
    spec, written = _built()
    out = spec.handler(IssueIngestKeyInput(tenant_id=TENANT))

    assert out.key.startswith("vmx_")
    assert len(written) == 1
    assert written[0].key_hash == hash_ingest_key(out.key)
    assert out.key not in written[0].model_dump_json()


def test_the_record_is_bound_to_the_requested_tenant() -> None:
    spec, written = _built()
    spec.handler(IssueIngestKeyInput(tenant_id=TENANT))

    assert written[0].tenant_id == UUID(TENANT)
    assert written[0].created_at == NOW


def test_the_gateway_url_is_returned_so_onboarding_need_not_hardcode_it() -> None:
    spec, _ = _built()
    out = spec.handler(IssueIngestKeyInput(tenant_id=TENANT))

    assert out.gateway_url == "https://gw.valuemaxx.dev"
    assert out.fingerprint.endswith(out.key[-4:])


def test_it_is_not_projected_onto_notify() -> None:
    """A digest that mails a live credential puts a credential in an inbox."""
    spec, _ = _built()

    assert Surface.NOTIFY not in spec.surfaces
    assert Surface.API in spec.surfaces
    assert spec.mode is Mode.REQUEST_RESPONSE


def test_two_issues_produce_two_distinct_keys() -> None:
    spec, written = _built()
    a = spec.handler(IssueIngestKeyInput(tenant_id=TENANT))
    b = spec.handler(IssueIngestKeyInput(tenant_id=TENANT))

    assert a.key != b.key
    assert written[0].key_hash != written[1].key_hash
