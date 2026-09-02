"""The artifact contract — what a customer pushes for us to run in a sandbox."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalArtifact,
    EvalBaseUrlEnv,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
)

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)


def _spec(**over: object) -> EvalRunnerSpec:
    kwargs: dict[str, object] = {
        "command": ("bun", "run", "eval"),
        "output_path": "out.json",
        "output_format": EvalOutputFormat.PROMPTFOO,
        "base_urls": (EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
        "timeout_seconds": 900,
    }
    kwargs.update(over)
    return EvalRunnerSpec(**kwargs)  # type: ignore[arg-type]


def _artifact(**over: object) -> EvalArtifact:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "call_site_id": "cs_1",
        "sprite": "acme-filter-content",
        "checkpoint": "v7",
        "egress": EvalEgressTier.GATEWAY_ONLY,
        "allowed_hosts": (),
        "spec": _spec(),
        "built_at": _NOW,
    }
    kwargs.update(over)
    return EvalArtifact(**kwargs)  # type: ignore[arg-type]


def test_an_artifact_is_pinned_to_a_checkpoint_that_cannot_move() -> None:
    """A floating pointer can move between approving a suite and running it.

    Pinning is what makes "the suite we ran is the suite they built" a fact.
    """
    assert _artifact().checkpoint == "v7"
    for bad in ("latest", "v0", "7", "v1.2.3", "", "head"):
        with pytest.raises(ValidationError):
            _artifact(checkpoint=bad)


def test_a_checkpoint_belongs_to_its_sprite_so_both_identify_the_artifact() -> None:
    """A checkpoint is not portable between sprites, so the pair is the identity."""
    assert _artifact().sprite == "acme-filter-content"
    for bad in ("Acme", "has_underscore", "-leading", "trailing-", ""):
        with pytest.raises(ValidationError):
            _artifact(sprite=bad)


def test_declaring_a_test_mode_is_not_optional() -> None:
    """A run that books real meetings while measuring cost per meeting is the worst
    failure this product could have, so an artifact without the declaration is
    unrepresentable rather than refused later."""
    assert _artifact().test_mode is True
    with pytest.raises(ValidationError):
        _artifact(test_mode=False)


def test_gateway_only_may_not_name_hosts() -> None:
    """Naming hosts it cannot reach is a lie about the tier, not a harmless extra."""
    with pytest.raises(ValidationError, match="gateway_only"):
        _artifact(allowed_hosts=("api.acme.com",))


def test_declared_hosts_must_actually_declare_one() -> None:
    """Otherwise it is gateway_only wearing a label that grants more."""
    with pytest.raises(ValidationError, match="at least one host"):
        _artifact(egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=())


def test_a_declared_host_is_a_hostname_and_nothing_cleverer() -> None:
    """A wildcard or a URL is an escape hatch out of the tier that allowed it."""
    ok = _artifact(egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=("api.acme.com",))
    assert ok.allowed_hosts == ("api.acme.com",)
    for bad in (
        "*",
        "*.acme.com",
        "https://api.acme.com",
        "api.acme.com/v1",
        "api.acme.com:443",
        "",
    ):
        with pytest.raises(ValidationError):
            _artifact(egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=(bad,))


def test_an_invocation_is_capped() -> None:
    """A suite is minutes. Anything longer is a hang, not a slow eval."""
    from valuemaxx.domain.eval import MAX_SANDBOX_SECONDS

    assert _artifact(spec=_spec(timeout_seconds=MAX_SANDBOX_SECONDS)).spec.timeout_seconds > 0
    with pytest.raises(ValidationError, match="cap"):
        _artifact(spec=_spec(timeout_seconds=MAX_SANDBOX_SECONDS + 1))


def test_the_same_host_twice_is_one_host() -> None:
    """A duplicate makes an allowlist look longer than the access it grants."""
    with pytest.raises(ValidationError, match="duplicate"):
        _artifact(
            egress=EvalEgressTier.DECLARED_HOSTS,
            allowed_hosts=("api.acme.com", "api.acme.com"),
        )
