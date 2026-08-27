"""Whose money an optimization policy is allowed to spend.

A hosted customer cannot set an environment variable on our servers, so their
provider key lives encrypted in the store and is named by a
``vmx://<tenant>/<provider>`` ref the eval runner resolves at spend time.

That ref is authority to spend a named customer's money, which makes where the
tenant comes from a security question rather than a plumbing one.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from valuemaxx.core.ids import TenantId

# ---- stored provider keys ------------------------------------------------------------
#
# A hosted customer cannot set an environment variable on our servers, so their key
# lives encrypted in the store and is named by a `vmx://<tenant>/<provider>` ref
# that the eval runner resolves at spend time.
#
# The tenant in that ref is authority to spend a specific customer's money, so it
# is derived here — from the credential that authenticated the request — and NEVER
# taken from the body. A caller who could write `vmx://<someone-else>/openai` into
# a policy could bill another customer's provider account for their own
# experiments. So a caller-supplied `vmx://` ref is refused outright, and the way
# to ask for your own stored key is a sentinel with no tenant in it at all.


def test_the_stored_sentinel_expands_to_the_calling_tenant() -> None:
    from valuemaxx.optimization.capabilities import STORED_SECRET_REF, expand_secret_refs

    tenant = TenantId(UUID("00000000-0000-4000-8000-0000000000aa"))

    expanded = expand_secret_refs(tenant, (("anthropic", STORED_SECRET_REF),))

    assert expanded == (("anthropic", f"vmx://{tenant}/anthropic"),)


def test_an_environment_variable_ref_is_left_alone() -> None:
    """The self-hosted path, where the operator and the key's owner are the same
    person. It must not start requiring the store."""
    from valuemaxx.optimization.capabilities import expand_secret_refs

    tenant = TenantId(UUID("00000000-0000-4000-8000-0000000000aa"))

    assert expand_secret_refs(tenant, (("anthropic", "ANTHROPIC_API_KEY"),)) == (
        ("anthropic", "ANTHROPIC_API_KEY"),
    )


def test_a_caller_may_not_name_another_tenants_stored_key() -> None:
    """The security case. Accepting this would let anyone spend any customer's
    provider budget by writing their tenant id into a policy."""
    from valuemaxx.optimization.capabilities import expand_secret_refs

    mine = TenantId(UUID("00000000-0000-4000-8000-0000000000aa"))
    theirs = "00000000-0000-4000-8000-0000000000bb"

    with pytest.raises(ValueError, match="never taken from the request"):
        expand_secret_refs(mine, (("anthropic", f"vmx://{theirs}/anthropic"),))


def test_a_caller_may_not_name_its_own_stored_key_either() -> None:
    """Even the honest spelling is refused: allowing it would mean the parser has to
    decide whose tenant is whose, and the sentinel makes that decision impossible
    to get wrong."""
    from valuemaxx.optimization.capabilities import expand_secret_refs

    mine = TenantId(UUID("00000000-0000-4000-8000-0000000000aa"))

    with pytest.raises(ValueError, match="never taken from the request"):
        expand_secret_refs(mine, (("anthropic", f"vmx://{mine}/anthropic"),))
