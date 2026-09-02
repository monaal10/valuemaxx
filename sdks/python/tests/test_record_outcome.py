"""``record_outcome_now`` — the Python half of "tell us when it worked".

TypeScript has had ``recordOutcomeNow`` since the start; Python callers wrote the POST by
hand, so "two calls, that is the whole integration" was true in one language only. This
mirrors the TS wire body field for field — a drift here binds outcomes differently
depending on which SDK the customer picked, which is the worst kind of bug to find.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

import pytest
from valuemaxx.core.ids import TenantId
from valuemaxx.sdk import track
from valuemaxx.sdk.outcomes import OutcomeRecorderConfig, record_outcome_now

if TYPE_CHECKING:
    from collections.abc import Mapping


class _Response:
    def __init__(self, status: int) -> None:
        self.status_code = status

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300


class _Poster:
    """Records the one POST the recorder makes."""

    def __init__(self, status: int = 202) -> None:
        self.status = status
        self.calls: list[tuple[str, Mapping[str, str], bytes]] = []

    def __call__(self, url: str, headers: Mapping[str, str], body: bytes) -> _Response:
        self.calls.append((url, headers, body))
        return _Response(self.status)


def _config(poster: _Poster) -> OutcomeRecorderConfig:
    return OutcomeRecorderConfig(
        tenant_id=TenantId(uuid4()),
        ingest_key="ingest-key-1",
        endpoint="https://api.valuemaxx.dev/",
        post=poster,
        now=lambda: __import__("datetime").datetime(2026, 9, 2, tzinfo=__import__("datetime").UTC),
        new_id=lambda: "outcome-id-1",
    )


def _body(poster: _Poster) -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads(poster.calls[0][2]))


def test_posts_to_bind_outcome_with_the_ingest_key() -> None:
    """test_posts_to_bind_outcome_with_the_ingest_key: path and auth header match TS."""
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster))
    url, headers, _ = poster.calls[0]
    assert url == "https://api.valuemaxx.dev/bind_outcome"
    assert headers["x-api-key"] == "ingest-key-1"
    assert headers["content-type"] == "application/json"


def test_signal_class_defaults_to_outcome_confirmed() -> None:
    """test_signal_class_defaults_to_outcome_confirmed: same default as TypeScript."""
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster))
    assert _body(poster)["signal_class"] == "outcome_confirmed"


def test_the_caller_cannot_promote_its_own_tier() -> None:
    """test_the_caller_cannot_promote_its_own_tier: tier is left null for the cascade.

    A caller that could stamp its own binding tier could mark a guess billing-grade.
    The backend decides, and it revalidates the run id before it does.
    """
    poster = _Poster()
    with track.run(run_id="run_7"):
        record_outcome_now("order_fulfilled", config=_config(poster))
    binding = _body(poster)["binding"]
    assert binding == {"run_id": "run_7", "tier": None, "bound_by": None}


def test_entity_keys_come_from_ambient_scope_not_the_call_site() -> None:
    """test_entity_keys_come_from_ambient_scope_not_the_call_site: as TS does."""
    poster = _Poster()
    with track.run(run_id="run_7", entity_keys={"alt_id": "alt_9"}):
        record_outcome_now("order_fulfilled", config=_config(poster))
    assert _body(poster)["entity_keys"] == [["alt_id", "alt_9"]]


def test_no_ambient_run_still_records_with_a_null_run_id() -> None:
    """test_no_ambient_run_still_records_with_a_null_run_id: unbound, not dropped.

    An outcome with no run is still a real business event. Dropping it would hide it;
    the cascade can bind it later by entity.
    """
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster))
    body = _body(poster)
    assert body["binding"]["run_id"] is None
    assert body["entity_keys"] == []


def test_a_failed_post_raises_so_the_caller_can_decide() -> None:
    """test_a_failed_post_raises_so_the_caller_can_decide: the direct path rejects.

    Unlike the fail-open capture path, a direct caller has a try/except and owns the
    choice. Silently swallowing would leave a hole in the billing-grade denominator
    that nothing reports.
    """
    poster = _Poster(status=500)
    with pytest.raises(RuntimeError, match="500"):
        record_outcome_now("order_fulfilled", config=_config(poster))


def test_source_marks_it_as_sdk_recorded() -> None:
    """test_source_marks_it_as_sdk_recorded: provenance is stated, not inferred."""
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster))
    assert _body(poster)["source"] == "valuemaxx-sdk"
