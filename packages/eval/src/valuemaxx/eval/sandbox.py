"""Running one arm inside a sandbox, and the egress policy that bounds it.

The executor is a seam, like ``runner.launch``: this module builds the request and the
policy, and something else actually starts a sandbox. That keeps the part with the sharp
edge — what the sandbox may reach — testable without a container runtime.

:class:`SandboxLauncher` deliberately satisfies the same shape as the CI runner's
launcher, so :func:`~valuemaxx.eval.runner.run_eval_job` never learns where a job ran.
One runner, two executors.

**The policy is constructed per invocation, never configured once and trusted.** Sprites
has no default-deny: unrestricted egress is its default and an empty rules array means
no enforcement at all. So an allowlist here is not the absence of rules but an explicit
terminal deny, and building it from the artifact every time is what stops a sandbox
silently running unrestricted because a stored policy was wrong or missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlsplit

from valuemaxx.core.eval import EvalEgressTier

if TYPE_CHECKING:
    from collections.abc import Mapping

    from valuemaxx.core.eval import EvalArtifact
    from valuemaxx.eval.runner import LaunchResult

# The rule that makes an allowlist an allowlist. Emitted last, always.
_DENY_ALL: Mapping[str, str] = {"domain": "*", "action": "deny"}


def network_policy_for(artifact: EvalArtifact, *, gateway_url: str) -> dict[str, object]:
    """Build the egress policy for one invocation of ``artifact``.

    The gateway is always allowed: a policy that blocked it would produce a run where
    no arm was ever served, which reads as a broken candidate rather than a broken
    policy. Everything else comes from the artifact's declared hosts, and the list ends
    in a deny-all.

    No wildcard is ever emitted, though Sprites accepts them. A customer declaring
    ``*.acme.com`` grants far more than they picture; the contract takes hostnames only
    and can widen later if a real case needs it.

    Raises:
        ValueError: the gateway URL has no host — an unreadable gateway must not
            degrade into a policy that allows everything.
    """
    host = urlsplit(gateway_url).hostname
    if not host:
        raise ValueError(
            f"cannot read a host from gateway url {gateway_url!r}; refusing to build a "
            "policy rather than emit one that allows everything"
        )

    rules: list[Mapping[str, str]] = [{"domain": host, "action": "allow"}]
    if artifact.egress is EvalEgressTier.DECLARED_HOSTS:
        rules.extend({"domain": declared, "action": "allow"} for declared in artifact.allowed_hosts)
    rules.append(_DENY_ALL)
    return {"rules": rules}


@dataclass(frozen=True, slots=True)
class SandboxLaunchRequest:
    """One sandbox invocation: where to run, from which state, and what it may reach.

    The client must apply ``network_policy`` and restore ``checkpoint`` BEFORE running
    the command. Restoring afterwards would run the suite against whatever the last run
    left behind; applying the policy afterwards would run it unrestricted.
    """

    sprite: str
    checkpoint: str
    command: tuple[str, ...]
    env: Mapping[str, str]
    network_policy: Mapping[str, object]
    timeout_seconds: int


class SandboxClient(Protocol):
    """Starts a sandbox, runs one command in it, and destroys it.

    Injected. The decision logic above stays testable without a container runtime, and
    the implementation is free to be Sprites, Fly Machines, or a local runner in tests.
    """

    def run(self, request: SandboxLaunchRequest) -> LaunchResult: ...


@dataclass(frozen=True, slots=True)
class SandboxLauncher:
    """Runs one arm in a sandbox, with the same interface as the CI runner's launcher."""

    artifact: EvalArtifact
    gateway_url: str
    client: SandboxClient

    def __call__(
        self,
        *,
        command: tuple[str, ...],
        env: dict[str, str],
        timeout_seconds: int,
    ) -> LaunchResult:
        """Run ``command`` in a fresh sandbox and return what it produced.

        The timeout is clamped to what the artifact declared: a caller asking for longer
        than the artifact was built for does not get it, because the cap is a property
        of what we agreed to run rather than of who asked.
        """
        return self.client.run(
            SandboxLaunchRequest(
                sprite=self.artifact.sprite,
                checkpoint=self.artifact.checkpoint,
                command=command,
                env=dict(env),
                network_policy=network_policy_for(self.artifact, gateway_url=self.gateway_url),
                timeout_seconds=min(timeout_seconds, self.artifact.spec.timeout_seconds),
            )
        )


__all__ = [
    "SandboxClient",
    "SandboxLaunchRequest",
    "SandboxLauncher",
    "network_policy_for",
]
