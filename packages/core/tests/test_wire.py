"""G1-CORE-WIRE: the cross-language run_id carry contract (T2 baggage + T3 inject).

``wire.py`` is the single source of truth for the two constants both SDKs stamp the
active run_id onto: the W3C-baggage key (T2) and the default injected field (T3).
Attribution reads the baggage key; onboarding proposes the injected field; both SDKs
produce them. Centralising them here — and diffing a generated JSON fixture against a
TS copy in CI — is what stops the Python and TypeScript producers from drifting.

The consumer halves of that contract are asserted where the consumers live
(``packages/attribution``, ``packages/onboarding``): core is published open-source and
cannot import a private package.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from valuemaxx.core import wire

if TYPE_CHECKING:
    from pathlib import Path


def test_baggage_key_is_the_w3c_run_id_key() -> None:
    """test_baggage_key_is_the_w3c_run_id_key: the T2 baggage key is stable + namespaced."""
    assert wire.BAGGAGE_RUN_ID_KEY == "valuemaxx.run_id"


def test_injected_field_is_dotted_metadata_path() -> None:
    """test_injected_field_is_dotted_metadata_path: the T3 default inject path is dotted."""
    assert wire.INJECTED_RUN_ID_FIELD == "metadata.atm_run_id"
    # a dotted passthrough path (container.leaf), never a bare leaf — the injector walks it.
    assert "." in wire.INJECTED_RUN_ID_FIELD


def test_generate_wire_fixture_matches_the_constants(tmp_path: Path) -> None:
    """test_generate_wire_fixture_matches_the_constants: the fixture serialises the source.

    The generated JSON the TS SDK consumes is exactly ``{baggage_run_id_key,
    injected_run_id_field}`` from the constants — byte-for-byte, sorted, trailing NL.
    """
    out = tmp_path / "run_id_wire.json"
    wire.generate_wire_fixture(out)
    payload = json.loads(out.read_text())
    assert payload == {
        "baggage_run_id_key": wire.BAGGAGE_RUN_ID_KEY,
        "injected_run_id_field": wire.INJECTED_RUN_ID_FIELD,
        "run_id_header": wire.RUN_ID_HEADER,
        "outcome_path": wire.OUTCOME_PATH,
        "outcome_key_header": wire.OUTCOME_KEY_HEADER,
        "outcome_fields": list(wire.OUTCOME_FIELDS),
    }
    # deterministic serialisation (sorted keys, 2-space indent, trailing newline).
    assert out.read_text() == json.dumps(payload, indent=2, sort_keys=True) + "\n"


def test_run_id_header_is_the_gateway_header() -> None:
    """test_run_id_header_is_the_gateway_header: the T1 header key is stable + namespaced."""
    assert wire.RUN_ID_HEADER == "x-vmx-run-id"


def test_wire_fixture_carries_the_run_id_header(tmp_path: Path) -> None:
    """test_wire_fixture_carries_the_run_id_header: TS gets the header from the fixture.

    The header the SDKs stamp and the gateway reads is a third leg of the same carry
    contract as the baggage key and the injected field. It rides the same generated
    fixture so the TypeScript producer cannot drift from the Python one.
    """
    out = tmp_path / "run_id_wire.json"
    wire.generate_wire_fixture(out)
    assert json.loads(out.read_text())["run_id_header"] == wire.RUN_ID_HEADER


def test_outcome_wire_names_the_route_and_auth_header() -> None:
    """test_outcome_wire_names_the_route_and_auth_header: one owner for the outcome call."""
    assert wire.OUTCOME_PATH == "/v1/outcome"
    assert wire.OUTCOME_KEY_HEADER == "x-vmx-key"


def test_outcome_wire_fields_are_the_alias_body() -> None:
    """test_outcome_wire_fields_are_the_alias_body: the field set both SDKs may send.

    Deliberately excludes `binding`, `tier` and `signal_class`. A caller that could send
    those would be asserting how much to trust its own event; the cascade decides the
    tier and the SignalClassMapper the class.
    """
    assert wire.OUTCOME_FIELDS == (
        "entity",
        "identifier",
        "name",
        "occurred_at",
        "run_id",
        "signal",
        "value",
    )
    for forbidden in ("binding", "tier", "signal_class", "tenant_id", "source"):
        assert forbidden not in wire.OUTCOME_FIELDS


def test_wire_fixture_carries_the_outcome_contract(tmp_path: Path) -> None:
    """test_wire_fixture_carries_the_outcome_contract: TS reads it from the fixture."""
    out = tmp_path / "run_id_wire.json"
    wire.generate_wire_fixture(out)
    payload = json.loads(out.read_text())
    assert payload["outcome_path"] == wire.OUTCOME_PATH
    assert payload["outcome_key_header"] == wire.OUTCOME_KEY_HEADER
    assert payload["outcome_fields"] == list(wire.OUTCOME_FIELDS)


def test_outcome_timestamp_matches_the_javascript_encoding() -> None:
    """test_outcome_timestamp_matches_the_javascript_encoding: one string, both languages.

    Python's ``datetime.isoformat()`` gives ``+00:00`` and JavaScript's ``toISOString()``
    gives ``.000Z``. Both are valid ISO 8601 for the same instant and they are different
    bytes, so two SDKs recording the same outcome produced two different timestamps.
    The backend parses either, which is exactly why nothing caught it.

    TypeScript cannot easily emit the ``+00:00`` form, so the canonical encoding is the
    JS one and Python conforms.
    """
    from datetime import UTC, datetime

    assert wire.outcome_timestamp(datetime(2026, 9, 2, tzinfo=UTC)) == "2026-09-02T00:00:00.000Z"


def test_outcome_timestamp_normalises_a_non_utc_instant() -> None:
    """test_outcome_timestamp_normalises_a_non_utc_instant: always UTC on the wire."""
    from datetime import UTC, datetime, timedelta, timezone

    aware = datetime(2026, 9, 2, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert wire.outcome_timestamp(aware) == "2026-09-02T00:00:00.000Z"
    assert wire.outcome_timestamp(aware.astimezone(UTC)) == "2026-09-02T00:00:00.000Z"
