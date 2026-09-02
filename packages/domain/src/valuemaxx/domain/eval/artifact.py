"""The artifact contract — what a customer pushes for us to run in a sandbox.

A sandbox runs customer code on our infrastructure. The whole design rests on the
customer's suite living in a sandbox we can restore to a known state, rather than us
reading their repository: that is what lets hosted execution happen without repo
access, without a build, and without their production credentials. See
``docs/plans/2026-09-01-hosted-eval-sandbox-design.md``.

An artifact is a **sprite plus a pinned checkpoint**. A checkpoint is scoped to its
sprite and is not portable between them, so the pair is the identity — not one or the
other. Each run restores that checkpoint before executing, so a suite that scribbled on
its own filesystem last time starts clean this time.

Four things are made unrepresentable rather than validated later, because each is a
way a run could look configured and be unsafe:

* **Pinned to a checkpoint version, never a floating pointer.** ``v7`` names bytes we
  approved; "the latest one" can move underneath us between approving a suite and
  running it. Pinning is the only form under which "the suite we ran is the suite they
  built" is a fact rather than a hope.
* **A declared test mode is mandatory.** ``test_mode`` is ``Literal[True]``, so an
  artifact that has not declared one cannot be constructed at all. A loop that books
  two hundred real meetings while measuring cost per meeting booked is the worst
  failure this product could have, and refusing at run time is later than it needs
  to be.
* **The egress tier and the host list agree.** ``gateway_only`` naming hosts is a lie
  about the tier; ``declared_hosts`` naming none is ``gateway_only`` wearing a label
  that grants more.
* **A declared host is a hostname.** Not a wildcard, not a URL, not a host:port — each
  of those is an escape hatch out of the tier that allowed it.
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Final, Literal

from pydantic import Field, model_validator
from valuemaxx.core.base import TenantScopedModel
from valuemaxx.domain.eval.customer_eval import EvalRunnerSpec

# A suite is minutes. Anything past this is a hang rather than a slow eval, and an
# invocation that never returns holds a sandbox open and bills for it. Braintrust caps
# a Lambda sandbox at 15 minutes, which is about the right shape.
MAX_SANDBOX_SECONDS: Final[int] = 900

# Sprite names are org-unique DNS-ish labels.
_SPRITE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")

# Sprites version checkpoints sequentially: v1, v5, v7. A bare number or a word like
# `latest` is refused - the point of pinning is that it cannot move.
_CHECKPOINT = re.compile(r"^v[1-9][0-9]*$")

# A DNS hostname and nothing cleverer. No scheme, no path, no port, no wildcard.
_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
    r"(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$"
)


class EvalEgressTier(StrEnum):
    """What a sandbox may reach. Unrestricted egress is deliberately not offered.

    ``gateway_only`` covers more than it sounds: an eval suite is supposed to be
    deterministic, and one whose answers change because a live index moved is not
    measuring the model. Freezing dependencies into fixtures is what a golden dataset
    already is.
    """

    GATEWAY_ONLY = "gateway_only"
    DECLARED_HOSTS = "declared_hosts"


def validate_egress_and_hosts(egress: EvalEgressTier, allowed_hosts: tuple[str, ...]) -> None:
    """Raise ``ValueError`` unless the tier and the host list describe the same grant.

    Shared by the artifact and the uploaded manifest deliberately. They are the same
    rule at two moments in one lifecycle, and two copies of it would be free to drift
    into a bundle that validates on upload and an artifact that cannot be built from it.

    Raises:
        ValueError: the tier and the hosts disagree, a host repeats, or a host is not
            a plain hostname.
    """
    if egress is EvalEgressTier.GATEWAY_ONLY and allowed_hosts:
        raise ValueError(
            "a gateway_only artifact may not name hosts; declaring hosts it cannot "
            "reach misdescribes what was granted"
        )
    if egress is EvalEgressTier.DECLARED_HOSTS and not allowed_hosts:
        raise ValueError(
            "declared_hosts needs at least one host; with none it is gateway_only "
            "wearing a label that grants more"
        )
    if len(set(allowed_hosts)) != len(allowed_hosts):
        raise ValueError("duplicate host in the allowlist; it grants no more access")
    for host in allowed_hosts:
        if not _HOSTNAME.match(host):
            raise ValueError(
                f"{host!r} is not a hostname; a wildcard, URL or host:port is an "
                "escape hatch out of the tier that allowed it"
            )


class EvalArtifact(TenantScopedModel):
    """A pushed, self-contained eval suite we may invoke on this call site's behalf."""

    call_site_id: str = Field(min_length=1)
    #: The sandbox holding this call site's suite. One per call site: loading a suite
    #: costs a load, and reloading it every run would need egress to wherever it lives -
    #: which is exactly what the egress tier is meant to forbid.
    sprite: str = Field(pattern=_SPRITE.pattern)
    #: The checkpoint restored before every run. Pinned, because a floating pointer can
    #: move between approving a suite and running it.
    checkpoint: str = Field(pattern=_CHECKPOINT.pattern)
    egress: EvalEgressTier
    allowed_hosts: tuple[str, ...] = ()
    #: The customer's assertion that running this suite has no external side effects.
    #: ``Literal[True]`` so it cannot be omitted or set false — under ``gateway_only``
    #: it is also structurally true, since an artifact that reaches nothing sends
    #: nothing.
    test_mode: Literal[True] = True
    spec: EvalRunnerSpec
    built_at: datetime

    @model_validator(mode="after")
    def _egress_and_hosts_agree(self) -> EvalArtifact:
        validate_egress_and_hosts(self.egress, self.allowed_hosts)
        return self

    @model_validator(mode="after")
    def _invocation_is_capped(self) -> EvalArtifact:
        if self.spec.timeout_seconds > MAX_SANDBOX_SECONDS:
            raise ValueError(
                f"timeout_seconds exceeds the {MAX_SANDBOX_SECONDS}s sandbox cap; a "
                "suite is minutes, and anything longer is a hang rather than a slow eval"
            )
        return self


__all__ = [
    "MAX_SANDBOX_SECONDS",
    "EvalArtifact",
    "EvalEgressTier",
    "validate_egress_and_hosts",
]
