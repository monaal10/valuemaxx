"""Resolving a provider key at the moment of use.

Two sources, and both have to keep working:

* **A self-hosted deployment** names an environment variable, exactly as before.
  Nothing about that path changes, and it must not start requiring a database.
* **A hosted tenant** has pasted a key into the console. Their ref names the tenant
  and provider instead, and the key is decrypted for the duration of one run.

The tenant is carried IN the ref rather than threaded through the runner factory,
because the factory is built once for the process and sees one candidate at a time.
Putting it in the ref means the resolver cannot be called without a tenant, which is
the property that matters: an unscoped resolve would spend another tenant's quota.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from valuemaxx.auth.secrets import SecretBox, generate_master_key
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval.models import ProviderKeyRef
from valuemaxx.domain.provider_key import ProviderCredential
from valuemaxx.server.provider_keys import (
    StoredKeyResolver,
    stored_key_ref,
)

TENANT = TenantId(UUID("00000000-0000-4000-8000-000000000001"))
OTHER = TenantId(UUID("00000000-0000-4000-8000-000000000002"))
NOW = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)
_MASTER = generate_master_key()


class _Keys:
    def __init__(self, box: SecretBox, owner: TenantId = TENANT) -> None:
        sealed = box.seal("sk-ant-STORED")
        self._owner = owner
        self._record = ProviderCredential(
            tenant_id=owner,
            id="pk_1",
            provider="anthropic",
            ciphertext=sealed.ciphertext,
            nonce=sealed.nonce,
            last_four="ORED",
            created_at=NOW,
        )

    def active_for(self, tenant: TenantId, provider: str) -> ProviderCredential | None:
        if tenant != self._owner or provider != self._record.provider:
            return None
        return self._record


def _resolver(box: SecretBox | None = None) -> StoredKeyResolver:
    resolved = box or SecretBox(_MASTER)
    return StoredKeyResolver(box=resolved, active_for=_Keys(resolved).active_for)


def test_a_stored_ref_decrypts_the_tenants_key() -> None:
    ref = ProviderKeyRef(provider="anthropic", secret_ref=stored_key_ref(TENANT, "anthropic"))

    assert _resolver().resolve(ref) == "sk-ant-STORED"


def test_an_environment_ref_still_reads_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The self-hosted path. It must not start requiring a database."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-FROM-ENV")
    ref = ProviderKeyRef(provider="anthropic", secret_ref="ANTHROPIC_API_KEY")

    assert _resolver().resolve(ref) == "sk-ant-FROM-ENV"


def test_a_ref_for_a_tenant_with_no_stored_key_fails_clearly() -> None:
    ref = ProviderKeyRef(provider="anthropic", secret_ref=stored_key_ref(OTHER, "anthropic"))

    with pytest.raises(KeyError, match="no stored anthropic key"):
        _resolver().resolve(ref)


def test_a_missing_environment_variable_still_fails_clearly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NOPE_API_KEY", raising=False)
    ref = ProviderKeyRef(provider="anthropic", secret_ref="NOPE_API_KEY")

    with pytest.raises(KeyError):
        _resolver().resolve(ref)


def test_a_malformed_stored_ref_is_refused_rather_than_treated_as_an_env_name() -> None:
    """Falling through would look up an environment variable literally named
    "vmx://garbage" — which is absent, so the error would blame the environment for
    what is actually a malformed reference."""
    ref = ProviderKeyRef(provider="anthropic", secret_ref="vmx://not-a-uuid/anthropic")

    with pytest.raises(ValueError, match="malformed"):
        _resolver().resolve(ref)


def test_the_ref_carries_the_tenant_so_it_cannot_be_resolved_without_one() -> None:
    assert stored_key_ref(TENANT, "openai") == f"vmx://{TENANT}/openai"


def test_a_wrong_master_key_is_a_loud_failure_not_a_silent_bad_key() -> None:
    """Decrypting to rubbish and sending it to a provider would look like the
    customer's key stopped working, and they would rotate a key that was fine."""
    resolver = StoredKeyResolver(
        box=SecretBox(generate_master_key()),
        active_for=_Keys(SecretBox(_MASTER)).active_for,
    )
    ref = ProviderKeyRef(provider="anthropic", secret_ref=stored_key_ref(TENANT, "anthropic"))

    with pytest.raises(ValueError, match="could not be decrypted"):
        resolver.resolve(ref)
