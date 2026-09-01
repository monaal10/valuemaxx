"""The artifact contract — what a customer pushes for us to run in a sandbox.

A sandbox runs customer code on our infrastructure. The whole design rests on the
customer pushing a SELF-CONTAINED artifact rather than us reading their repository:
that is what lets hosted execution happen without repo access, without a build, and
without their production credentials. See
``docs/plans/2026-09-01-hosted-eval-sandbox-design.md``.

Four things are made unrepresentable rather than validated later, because each is a
way a run could look configured and be unsafe:

* **Pinned by digest, never a tag.** A tag can be repointed after we approved what it
  named. A digest is the only form under which "the artifact we ran is the artifact
  they built" is a fact rather than a hope.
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
from valuemaxx.core.eval.customer_eval import EvalRunnerSpec

# A suite is minutes. Anything past this is a hang rather than a slow eval, and an
# invocation that never returns holds a sandbox open and bills for it. Braintrust caps
# a Lambda sandbox at 15 minutes, which is about the right shape.
MAX_SANDBOX_SECONDS: Final[int] = 900

# `sha256:` plus 64 hex. Deliberately not accepting a bare hex string: the algorithm
# prefix is what makes the digest self-describing when a second one is ever supported.
_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")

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


class EvalArtifact(TenantScopedModel):
    """A pushed, self-contained eval suite we may invoke on this call site's behalf."""

    call_site_id: str = Field(min_length=1)
    digest: str = Field(pattern=_DIGEST.pattern)
    #: Where the artifact lives, for a human to recognise. Descriptive: the digest is
    #: what identifies it, and a reference cannot change which bytes run.
    reference: str = Field(min_length=1)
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
        if self.egress is EvalEgressTier.GATEWAY_ONLY and self.allowed_hosts:
            raise ValueError(
                "a gateway_only artifact may not name hosts; declaring hosts it cannot "
                "reach misdescribes what was granted"
            )
        if self.egress is EvalEgressTier.DECLARED_HOSTS and not self.allowed_hosts:
            raise ValueError(
                "declared_hosts needs at least one host; with none it is gateway_only "
                "wearing a label that grants more"
            )
        if len(set(self.allowed_hosts)) != len(self.allowed_hosts):
            raise ValueError("duplicate host in the allowlist; it grants no more access")
        for host in self.allowed_hosts:
            if not _HOSTNAME.match(host):
                raise ValueError(
                    f"{host!r} is not a hostname; a wildcard, URL or host:port is an "
                    "escape hatch out of the tier that allowed it"
                )
        return self

    @model_validator(mode="after")
    def _invocation_is_capped(self) -> EvalArtifact:
        if self.spec.timeout_seconds > MAX_SANDBOX_SECONDS:
            raise ValueError(
                f"timeout_seconds exceeds the {MAX_SANDBOX_SECONDS}s sandbox cap; a "
                "suite is minutes, and anything longer is a hang rather than a slow eval"
            )
        return self


__all__ = ["MAX_SANDBOX_SECONDS", "EvalArtifact", "EvalEgressTier"]
