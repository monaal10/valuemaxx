"""``record_outcome_now`` — the Python half of "tell us when it worked".

TypeScript has had ``recordOutcomeNow`` since the start; Python callers wrote the POST by
hand, so "two calls, that is the whole integration" was true in one language only. This
mirrors the TS wire body field for field — a drift here binds outcomes differently
depending on which SDK the customer picked, which is the worst kind of bug to find.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

import pytest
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
        ingest_key="ingest-key-1",
        endpoint="https://gw.valuemaxx.dev/",
        post=poster,
        now=lambda: datetime(2026, 9, 2, tzinfo=UTC),
    )


def _body(poster: _Poster) -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads(poster.calls[0][2]))


def test_posts_to_the_gateway_outcome_route() -> None:
    """test_posts_to_the_gateway_outcome_route: one base URL, the documented path.

    The gateway forwards /v1/outcome to the backend's alias. Posting straight to the
    backend's bind_outcome would make the host configure a SECOND address and hand-build
    a full OutcomeEvent — the exact thing the alias exists to avoid.
    """
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster))
    url, headers, _ = poster.calls[0]
    assert url == "https://gw.valuemaxx.dev/v1/outcome"
    assert headers["x-vmx-key"] == "ingest-key-1"
    assert headers["content-type"] == "application/json"


def test_no_signal_class_is_sent_unless_the_caller_asks() -> None:
    """test_no_signal_class_is_sent_unless_the_caller_asks: the system owns the class.

    The old TS body hard-coded ``signal_class: "outcome_confirmed"`` client-side, which
    is a caller asserting how much to trust its own event — the thing the
    ``signal_class_never_user_set`` conformance rule exists to forbid. Omitting it lets
    the backend's SignalClassMapper decide, which is where that decision belongs.
    """
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster))
    assert "signal_class" not in _body(poster)
    assert "signal" not in _body(poster)


def test_the_caller_states_what_happened_never_how_much_to_trust_it() -> None:
    """test_the_caller_states_what_happened_never_how_much_to_trust_it: no tier on the wire.

    The alias body carries no binding envelope at all, so a caller cannot assert a tier
    even by accident. The cascade decides it and revalidates the run.
    """
    poster = _Poster()
    with track.run(run_id="run_7"):
        record_outcome_now("order_fulfilled", config=_config(poster))
    body = _body(poster)
    assert body["run_id"] == "run_7"
    assert "binding" not in body
    assert "tier" not in body


def test_entity_keys_come_from_ambient_scope_not_the_call_site() -> None:
    """test_entity_keys_come_from_ambient_scope_not_the_call_site: as TS does."""
    poster = _Poster()
    with track.run(run_id="run_7", entity_keys={"alt_id": "alt_9"}):
        record_outcome_now("order_fulfilled", config=_config(poster))
    assert _body(poster)["entity"] == {"alt_id": "alt_9"}


def test_no_ambient_run_still_records_with_a_null_run_id() -> None:
    """test_no_ambient_run_still_records_with_a_null_run_id: unbound, not dropped.

    An outcome with no run is still a real business event. Dropping it would hide it;
    the cascade can bind it later by entity.
    """
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster))
    body = _body(poster)
    assert "run_id" not in body
    assert "entity" not in body


def test_a_failed_post_raises_so_the_caller_can_decide() -> None:
    """test_a_failed_post_raises_so_the_caller_can_decide: the direct path rejects.

    Unlike the fail-open capture path, a direct caller has a try/except and owns the
    choice. Silently swallowing would leave a hole in the billing-grade denominator
    that nothing reports.
    """
    poster = _Poster(status=500)
    with pytest.raises(RuntimeError, match="500"):
        record_outcome_now("order_fulfilled", config=_config(poster))


def test_an_identifier_makes_a_retry_idempotent() -> None:
    """test_an_identifier_makes_a_retry_idempotent: the caller's id is the dedup key.

    The store upserts on it, so an at-least-once sender that repeats an identifier
    overwrites its own row instead of inflating the outcome denominator.
    """
    poster = _Poster()
    record_outcome_now("order_fulfilled", config=_config(poster), identifier="order-42")
    assert _body(poster)["identifier"] == "order-42"
