"""Saving, listing and revoking a customer's provider keys.

Capabilities rather than bespoke console routes, for the same reason ingest key
issuance is: the console is a projection like the CLI, and a key you can only paste
into a browser is a key a deploy script cannot rotate.

The rule every test here exists to hold: the plaintext key crosses the wire exactly
once, inbound, and never comes back out.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from valuemaxx.auth.capabilities import (
    build_list_provider_keys,
    build_revoke_provider_key,
    build_save_provider_key,
)
from valuemaxx.auth.secrets import SecretBox, generate_master_key
from valuemaxx.capabilities import Surface

if TYPE_CHECKING:
    from valuemaxx.domain.provider_key import ProviderCredential

TENANT = UUID("00000000-0000-4000-8000-000000000001")
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)
_MASTER = generate_master_key()


class _Store:
    def __init__(self) -> None:
        self.saved: list[ProviderCredential] = []
        self.revoked: list[tuple[str, datetime]] = []

    def save(self, credential: ProviderCredential) -> None:
        self.saved = [c for c in self.saved if c.provider != credential.provider]
        self.saved.append(credential)

    def list_for(self, _tenant: object) -> list[ProviderCredential]:
        return list(self.saved)

    def revoke(self, _tenant: object, provider: str, revoked_at: datetime) -> None:
        self.revoked.append((provider, revoked_at))


def _save_spec(store: _Store):  # noqa: ANN202 — CapabilitySpec, inferred
    return build_save_provider_key(save=store.save, box=SecretBox(_MASTER), now=lambda: NOW)


def test_the_key_is_stored_encrypted_and_not_in_plaintext() -> None:
    store = _Store()
    spec = _save_spec(store)

    spec.handler(
        spec.input_model.model_validate(
            {"tenant_id": str(TENANT), "provider": "anthropic", "key": "sk-ant-REALKEY"}
        )
    )

    stored = store.saved[0]
    assert "REALKEY" not in stored.ciphertext
    assert SecretBox(_MASTER).open_parts(stored.ciphertext, stored.nonce) == "sk-ant-REALKEY"


def test_the_response_never_returns_the_key() -> None:
    """The one rule. A key that comes back out is a key in a browser history, a
    proxy log and a screenshot."""
    store = _Store()
    spec = _save_spec(store)

    result = spec.handler(
        spec.input_model.model_validate(
            {"tenant_id": str(TENANT), "provider": "anthropic", "key": "sk-ant-REALKEY"}
        )
    )

    assert "REALKEY" not in result.model_dump_json()
    assert result.last_four == "LKEY"


def test_a_blank_key_is_refused() -> None:
    """Saving an empty key would look like success and then fail at the provider,
    where the error says nothing about what went wrong here."""
    spec = _save_spec(_Store())

    with pytest.raises(ValueError, match="key"):
        spec.input_model.model_validate(
            {"tenant_id": str(TENANT), "provider": "anthropic", "key": "   "}
        )


def test_surrounding_whitespace_is_trimmed() -> None:
    """Pasting from a provider console picks up a trailing newline surprisingly
    often, and the provider rejects it with a generic 401."""
    store = _Store()
    spec = _save_spec(store)

    spec.handler(
        spec.input_model.model_validate(
            {"tenant_id": str(TENANT), "provider": "anthropic", "key": "  sk-ant-REALKEY\n"}
        )
    )

    stored = store.saved[0]
    assert SecretBox(_MASTER).open_parts(stored.ciphertext, stored.nonce) == "sk-ant-REALKEY"


def test_an_unknown_provider_is_refused() -> None:
    """A typo'd provider would store a key that nothing ever reads, and the user
    would see "saved" while their optimization silently never ran."""
    spec = _save_spec(_Store())

    with pytest.raises(ValueError, match="provider"):
        spec.input_model.model_validate(
            {"tenant_id": str(TENANT), "provider": "opemai", "key": "sk-x"}
        )


def test_listing_returns_hints_and_never_ciphertext() -> None:
    """Not even the ciphertext: it is not usable, but it is the thing an attacker
    with the master key needs, and there is no reason for it to leave the server."""
    store = _Store()
    save = _save_spec(store)
    save.handler(
        save.input_model.model_validate(
            {"tenant_id": str(TENANT), "provider": "anthropic", "key": "sk-ant-REALKEY"}
        )
    )
    spec = build_list_provider_keys(list_keys=store.list_for)

    result = spec.handler(spec.input_model.model_validate({"tenant_id": str(TENANT)}))

    body = result.model_dump_json()
    assert "REALKEY" not in body
    assert "ciphertext" not in body
    assert result.keys[0].provider == "anthropic"
    assert result.keys[0].last_four == "LKEY"


def test_revoking_records_the_time() -> None:
    store = _Store()
    spec = build_revoke_provider_key(revoke=store.revoke, now=lambda: NOW)

    spec.handler(
        spec.input_model.model_validate({"tenant_id": str(TENANT), "provider": "anthropic"})
    )

    assert store.revoked == [("anthropic", NOW)]


def test_saving_a_key_is_not_exposed_to_agents() -> None:
    """Listing and revoking are fine for an agent; pasting a live credential
    through one is not. A prompt-injected agent that can save a provider key can
    redirect a tenant's spend to a key an attacker controls."""
    assert _save_spec(_Store()).surfaces == Surface.API | Surface.CLI
    assert build_list_provider_keys(list_keys=_Store().list_for).surfaces == (
        Surface.API | Surface.MCP | Surface.CLI
    )
