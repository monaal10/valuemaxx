"""The placeholder a sandbox sends where a provider key would go.

A hosted eval runs in a sandbox that holds no credentials, and the gateway attaches the
customer's real key on their behalf. That works for anything speaking plain HTTP — but
most provider SDKs and harnesses REFUSE TO SEND A REQUEST AT ALL when their key
environment variable is unset. promptfoo does exactly this: "Missing ANTHROPIC_API_KEY",
no call attempted, nothing for a gateway to fix.

So the sandbox sends this sentinel instead of nothing. It is not a credential and
grants nothing anywhere: its only job is to satisfy a client-side presence check so the
request is actually made, at which point the gateway recognises it and swaps in the
real key.

Recognising an exact sentinel — rather than replacing whatever credential turns up — is
what keeps the two cases apart. A caller who sent their OWN key keeps it, because they
are paying and silently redirecting their spend would be worse than failing.
"""

from __future__ import annotations

from typing import Final

#: Deliberately self-describing. Anyone who finds it in a log or an env dump should be
#: able to tell at a glance that it is a placeholder and not a leaked secret.
MANAGED_PROVIDER_KEY: Final[str] = "vmx-managed-provider-key-not-a-secret"


def is_managed_placeholder(value: str) -> bool:
    """True iff ``value`` is the sentinel, ignoring an SDK's bearer prefix.

    Some clients send the key bare (Anthropic's ``x-api-key``) and others wrap it
    (``Authorization: Bearer <key>``). Both must be recognised, or the swap would work
    for one provider and silently not for another.
    """
    candidate = value.strip()
    prefix = "bearer "
    if candidate.lower().startswith(prefix):
        candidate = candidate[len(prefix) :].strip()
    return candidate == MANAGED_PROVIDER_KEY


__all__ = ["MANAGED_PROVIDER_KEY", "is_managed_placeholder"]
