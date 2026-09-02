"""Resolving a provider key at the moment of use.

Two sources, and both keep working:

* **A self-hosted deployment** names an environment variable, exactly as before.
  That path does not change and does not start requiring a database.
* **A hosted tenant** has pasted a key into the console. Their ref names the tenant
  and the provider, and the key is decrypted for the duration of one run.

The tenant is carried IN the ref rather than threaded through the runner factory.
The factory is built once for the process and sees one candidate at a time, so a
separate tenant argument would have to be plumbed through several layers that have
no other reason to know about tenancy. Putting it in the ref means the resolver
cannot be called without a tenant at all — which is the property that matters, since
an unscoped resolve would spend another tenant's provider quota.

Plaintext exists here for the lifetime of one call and is never returned by a read
API, never placed on a model, and never logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from valuemaxx.core.ids import TenantId

if TYPE_CHECKING:
    from collections.abc import Callable

    from valuemaxx.auth.secrets import SecretBox
    from valuemaxx.domain.eval.models import ProviderKeyRef
    from valuemaxx.domain.provider_key import ProviderCredential

    ActiveKeyLookup = Callable[[TenantId, str], "ProviderCredential | None"]

_SCHEME = "vmx://"


def stored_key_ref(tenant_id: TenantId, provider: str) -> str:
    """The secret ref naming a tenant's stored key for one provider."""
    return f"{_SCHEME}{tenant_id}/{provider}"


@dataclass(frozen=True, slots=True)
class StoredKeyResolver:
    """Resolves a :class:`ProviderKeyRef` from the store, or from the environment."""

    box: SecretBox
    active_for: ActiveKeyLookup

    def resolve(self, ref: ProviderKeyRef) -> str:
        """Return the plaintext key for one run.

        Raises:
            ValueError: the ref looks like a stored ref but is malformed, or the
                stored key could not be decrypted.
            KeyError: there is no such key, in either source.
        """
        if not ref.secret_ref.startswith(_SCHEME):
            # The self-hosted path, unchanged: a KeyError names the missing variable.
            return os.environ[ref.secret_ref]

        tenant, provider = _parse(ref.secret_ref)
        record = self.active_for(tenant, provider)
        if record is None:
            msg = f"no stored {provider} key for this workspace"
            raise KeyError(msg)
        # A wrong master key raises here rather than returning rubbish. Sending
        # rubbish to a provider would look like the customer's key stopped working,
        # and they would rotate a key that was fine.
        return self.box.open_parts(record.ciphertext, record.nonce)


def _parse(secret_ref: str) -> tuple[TenantId, str]:
    """Split ``vmx://<tenant>/<provider>``, or refuse.

    Refusing beats falling through to the environment: that would look up a variable
    literally named ``vmx://garbage``, find nothing, and blame the environment for
    what is actually a malformed reference.
    """
    body = secret_ref[len(_SCHEME) :]
    raw_tenant, separator, provider = body.partition("/")
    if not separator or not provider:
        msg = f"malformed stored key reference: {secret_ref!r}"
        raise ValueError(msg)
    try:
        tenant = TenantId(UUID(raw_tenant))
    except ValueError as exc:
        msg = f"malformed stored key reference: {secret_ref!r}"
        raise ValueError(msg) from exc
    return tenant, provider


__all__ = ["StoredKeyResolver", "stored_key_ref"]
