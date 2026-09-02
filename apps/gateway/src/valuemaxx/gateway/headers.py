"""The gateway's request contract: what a caller may say with headers alone.

This is the entire integration surface. A host swaps its ``baseURL`` and sets these
on the client it already has — no SDK, no run boundary, no flush:

* ``x-vmx-key`` — which tenant this is (resolved server-side, never from a body)
* ``x-vmx-run-id`` — what unit of work this call belongs to
* ``x-vmx-agent`` — which agent to group it under
* ``x-vmx-entity-*`` — durable business ids the unit is about
* ``x-vmx-outcome`` — the business outcome this call completes
* ``x-vmx-call-site`` — a confirmed call site eligible for bounded deployment
* ``x-vmx-bypass`` — the immediate original-config escape hatch
* ``x-vmx-experiment`` / ``x-vmx-variant`` / ``x-vmx-variants`` / ``x-vmx-app``

Every ``x-vmx-*`` header is STRIPPED before the request is forwarded: the provider
sees exactly the request the host wrote.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from urllib.parse import unquote

from valuemaxx.core.wire import RUN_ID_HEADER

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

VMX_PREFIX = "x-vmx-"
H_KEY = "x-vmx-key"
# One owner: the SDKs stamp this and the gateway reads it, so the literal lives in
# core.wire beside the baggage key and the injected field, and rides the same
# generated fixture out to the TypeScript producer.
H_RUN_ID = RUN_ID_HEADER
H_AGENT = "x-vmx-agent"
H_OUTCOME = "x-vmx-outcome"
H_ENTITY_PREFIX = "x-vmx-entity-"
H_EXPERIMENT = "x-vmx-experiment"
H_VARIANT = "x-vmx-variant"
H_VARIANTS = "x-vmx-variants"
H_APP = "x-vmx-app"
H_CALL_SITE = "x-vmx-call-site"
H_BYPASS = "x-vmx-bypass"
H_CAPTURE_CONTENT = "x-vmx-capture-content"
H_BAGGAGE = "baggage"
H_RUN_ID_ECHO = RUN_ID_HEADER

BAGGAGE_RUN_ID_KEY = "valuemaxx.run_id"
"""The W3C baggage key the backend's resolver reads. Must match ``core.wire``."""

_DROPPED_UPSTREAM = frozenset({"host", "content-length", "accept-encoding"})


@dataclass(frozen=True, slots=True)
class CaptureIntent:
    """Everything the caller said about this call, parsed once."""

    key: str | None
    run_id: str
    run_id_was_minted: bool
    agent_name: str | None
    entity_keys: Mapping[str, str]
    outcome: str | None
    experiment: str | None
    variant: str | None
    variants: tuple[str, ...]
    app: str | None
    call_site_id: str | None
    bypass_optimization: bool
    capture_content: bool


def _get(headers: Mapping[str, str], name: str) -> str | None:
    """Case-insensitive lookup returning a trimmed value, or ``None`` if blank."""
    for key, value in headers.items():
        if key.lower() == name:
            trimmed = value.strip()
            return trimmed or None
    return None


def _is_truthy(raw: str | None) -> bool:
    """The three spellings people actually send. Anything else is false."""
    return raw is not None and raw.strip().lower() in {"1", "true", "on"}


def _parse_variants(raw: str | None) -> tuple[str, ...]:
    """The declared arms, trimmed and de-blanked.

    A malformed list degrades to no arms — and therefore to no assignment — rather
    than producing an arm named "" or a one-armed comparison, either of which
    records traffic as belonging to an experiment that cannot be analysed.
    """
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _parse_baggage_run_id(raw: str | None) -> str | None:
    """Extract the run id from a W3C ``baggage`` header, or ``None``."""
    if not raw:
        return None
    for member in raw.split(","):
        key, sep, value = member.partition("=")
        if not sep or key.strip() != BAGGAGE_RUN_ID_KEY:
            continue
        # Baggage values may carry `;`-suffixed properties; the value ends at the first.
        candidate = value.split(";")[0].strip()
        if candidate:
            return unquote(candidate)
    return None


def read_intent(headers: Mapping[str, str], *, mint_id: Callable[[], str]) -> CaptureIntent:
    """Read the capture intent from a request's headers.

    Never raises: a malformed value degrades that one field rather than the
    request. Capture is best-effort by construction — the caller's LLM call is not.
    """
    explicit = _get(headers, H_RUN_ID)
    carried = explicit or _parse_baggage_run_id(_get(headers, H_BAGGAGE))

    entity_keys: dict[str, str] = {}
    for name, value in headers.items():
        lower = name.lower()
        if not lower.startswith(H_ENTITY_PREFIX) or not value.strip():
            continue
        key = lower[len(H_ENTITY_PREFIX) :].replace("-", "_")
        if key:
            entity_keys[key] = value.strip()

    return CaptureIntent(
        key=_get(headers, H_KEY),
        run_id=carried or mint_id(),
        run_id_was_minted=carried is None,
        agent_name=_get(headers, H_AGENT),
        entity_keys=entity_keys,
        outcome=_get(headers, H_OUTCOME),
        experiment=_get(headers, H_EXPERIMENT),
        variant=_get(headers, H_VARIANT),
        variants=_parse_variants(_get(headers, H_VARIANTS)),
        app=_get(headers, H_APP),
        call_site_id=_get(headers, H_CALL_SITE),
        bypass_optimization=_is_truthy(_get(headers, H_BYPASS)),
        capture_content=_is_truthy(_get(headers, H_CAPTURE_CONTENT)),
    )


def forwardable_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Everything the host sent, minus our own control metadata.

    ``host`` goes too — it names the gateway, and forwarding it would make the
    provider reject the request or route it somewhere unintended.

    ``accept-encoding`` is dropped so the provider replies uncompressed. The
    gateway must READ the response to count tokens, and it re-emits the body under
    the provider's original ``content-encoding``; forwarding this would promise the
    client an encoding the capture branch has already decoded away.
    """
    return {
        name: value
        for name, value in headers.items()
        if not name.lower().startswith(VMX_PREFIX) and name.lower() not in _DROPPED_UPSTREAM
    }


def assign_variant(run_id: str, experiment: str, variants: Iterable[str]) -> str | None:
    """Deterministically assign a unit of work to an experiment arm.

    Assignment is a pure function of ``(experiment, run_id)`` rather than random,
    because a unit is many calls: a run that draws arm A on its first call and arm
    B on its second has been served by both models, so its outcome belongs to
    neither and the experiment measures a blend instead of a comparison. Hashing
    gives that stability with no state to store and no coordination between
    processes.

    The experiment name is folded into the hash so two experiments do not
    correlate. Sharing one hash would put the same runs in the "first" arm of every
    experiment, silently inheriting each experiment's selection effects into the next.
    """
    arms = tuple(variants)
    if not experiment or not arms:
        return None
    digest = hashlib.sha256(f"{experiment}:{run_id}".encode()).digest()
    # Four bytes is ample: 2^32 buckets over a handful of arms, and the modulo bias
    # at that ratio is far below the noise any experiment tolerates.
    bucket = int.from_bytes(digest[:4], "big")
    return arms[bucket % len(arms)]


def with_assigned_variant(intent: CaptureIntent, variants: Iterable[str]) -> CaptureIntent:
    """Fill in the arm the gateway is responsible for choosing.

    Three rules, in priority order, each protecting a different thing:

    1. **A host-supplied variant always wins.** A host running its own assignment —
       a feature flag, a staged rollout — is the authority on which arm served this
       call. Relabelling it would make the recorded arm disagree with the model that
       actually ran, which is worse than not recording an arm at all.
    2. **No experiment means no arm.** Ordinary traffic passes through untouched;
       stamping it would enrol every unrelated call in a comparison nobody declared.
    3. **Otherwise the gateway assigns.** This is why the function exists: a host
       choosing its own arms has no randomisation guarantee, and any correlation
       between that choice and traffic source, time of day or customer size gets
       measured as if it were the model's effect.
    """
    if intent.variant or not intent.experiment:
        return intent
    variant = assign_variant(intent.run_id, intent.experiment, variants)
    return replace(intent, variant=variant) if variant else intent


__all__ = [
    "BAGGAGE_RUN_ID_KEY",
    "H_BAGGAGE",
    "H_KEY",
    "H_RUN_ID_ECHO",
    "H_VARIANT",
    "VMX_PREFIX",
    "CaptureIntent",
    "assign_variant",
    "forwardable_headers",
    "read_intent",
    "with_assigned_variant",
]
