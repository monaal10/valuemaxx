"""The one place this gateway may change a request, and everything that bounds it.

Invariant 2 of the proxy is "never change the request". This module is its single,
narrow exception, and every rule here exists to keep the exception from widening.

Two ways a request can be changed, and they are NOT symmetric:

* **A deployment rollout** rewrites traffic the host never opted into per request. It
  must therefore prove the configuration is the one that was measured (a source-config
  match), that the call site is confirmed, and that this run falls inside the ramp.
* **An experiment arm** applies only because the caller ADDRESSED it — the eval runner
  set a base URL of ``/x/<token>/<variant>/...``. There is no source match, because an
  eval legitimately sends configurations that never appeared in production and matching
  would refuse every one of them. The token is the scope.

Both are off unless enforcement is explicitly enabled, and every invalid or unparseable
state returns the original bytes. Observe-only is the default, not a convention.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import TYPE_CHECKING, Final, NamedTuple, cast

from valuemaxx.core import is_managed_placeholder

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

# The three request-body levers authorized for this slice. Anything else — temperature,
# tools, the prompt itself — is out of bounds: we may change how an output is produced,
# never what was asked for.
_LEVERS: Final[frozenset[str]] = frozenset({"model", "reasoningEffort", "maxTokens"})

_OPENAI_LIKE: Final[frozenset[str]] = frozenset({"openai", "openrouter", "deepseek"})


class ExperimentArm(NamedTuple):
    """One arm: a variant name and a bounded patch. An EMPTY patch is the incumbent."""

    variant: str
    patch: dict[str, object]


class ExperimentPolicy(NamedTuple):
    """The arms currently being measured, and what may address them."""

    experiment_id: str
    provider: str
    call_site_id: str
    arms: tuple[ExperimentArm, ...]
    job_token: str | None
    source_model: str | None
    #: The customer's own provider key, for arms this gateway serves on their behalf.
    #: Present only for hosted eval runs: a sandbox holds no credentials, so the key
    #: rides with the policy for the life of one experiment and is dropped when the
    #: policy is withdrawn. ``None`` for every other deployment, which then behaves
    #: exactly as before and forwards whatever the caller sent.
    provider_key: str | None


class PreparedRequest(NamedTuple):
    """The bytes to send upstream, and which arm (if any) they were prepared for.

    ``applied=False`` with a variant set is the important state. If a candidate arm
    cannot be served, the request goes upstream as the incumbent — and if that were
    reported as nothing, both arms would be the incumbent and EVERY candidate would look
    at parity. A false equivalence is worse than a missing result.
    """

    body: bytes
    variant: str | None
    applied: bool


def _with_usage_accounting(body: bytes) -> bytes:
    """Ask OpenRouter to report what it charged.

    OpenRouter returns ``usage.cost`` only when the request opts in, and that figure is
    the one authoritative cost any provider gives us: it becomes
    ``provider_reconciled`` rather than a list-price estimate off a card. Without it a
    caller's spend reads as nothing at all, which is what sent a real customer to
    support.

    This is the narrow carve-out to invariant 2. It adds one field that the provider
    reads as "tell me the price" and changes nothing about the completion: not the
    model, not the messages, not the tools, not the sampling. A caller who set ``usage``
    themselves keeps theirs, and a body we cannot parse is returned untouched, because
    invariant 1 outranks this and no cost number is worth a broken request.
    """
    if not body:
        return body
    try:
        parsed = json.loads(body)
    except (ValueError, TypeError):
        return body
    if not isinstance(parsed, dict):
        return body
    typed = cast("dict[str, object]", parsed)
    if "usage" in typed:
        return body
    patched: dict[str, object] = dict(typed)
    patched["usage"] = {"include": True}
    try:
        return json.dumps(patched).encode()
    except (TypeError, ValueError):
        return body


def prepare_request_body(
    *,
    provider: str,
    body: bytes,
    job_token: str | None = None,
    variant: str | None = None,
    policy_raw: str | None = None,
    enforcement_enabled: bool = False,
    bypass: bool = False,
) -> PreparedRequest:
    """Return the bytes to forward, and the arm they were prepared for.

    Args:
        provider: the route's provider.
        body: the host's own request body, forwarded unchanged unless an arm applies.
        job_token: the token from the request's arm address, if it had one.
        variant: the arm the request addressed.
        policy_raw: the experiment policy, as delivered by the control plane.
        enforcement_enabled: the kill switch. Disabled still REPORTS an addressed arm as
            unserved, rather than quietly turning a candidate into a second incumbent.
        bypass: the host's own escape hatch; beats everything.

    Returns:
        The original bytes and no arm, or the patched bytes and the arm they serve.
    """
    unchanged = PreparedRequest(body=body, variant=None, applied=False)
    if bypass or not body:
        return unchanged

    # Before any arm logic: OpenRouter will not tell us what it charged unless asked.
    # This runs for every OpenRouter request, arm or not, because every request's cost
    # is worth having.
    if provider == "openrouter":
        body = _with_usage_accounting(body)
        unchanged = PreparedRequest(body=body, variant=None, applied=False)

    arm = _matching_arm(
        provider=provider, body=body, job_token=job_token, variant=variant, policy_raw=policy_raw
    )
    if arm is None:
        return unchanged

    unserved = PreparedRequest(body=body, variant=arm.variant, applied=False)
    if not enforcement_enabled:
        return unserved
    if not _has_lever(arm.patch):
        # The incumbent arm: the host's own body IS the configuration under test.
        return PreparedRequest(body=body, variant=arm.variant, applied=True)
    patched = apply_bounded_patch(provider, body, arm.patch)
    if patched is None:
        return unserved
    return PreparedRequest(body=patched, variant=arm.variant, applied=True)


def _matching_arm(
    *,
    provider: str,
    body: bytes,
    job_token: str | None,
    variant: str | None,
    policy_raw: str | None,
) -> ExperimentArm | None:
    """The arm this request asked to be in, if the policy names it.

    Gated on the source model because a harness makes calls that are NOT the call site
    under test: promptfoo's ``llm-rubric`` grader runs through the same SDK, the same
    base-url variable and so the same gateway. Without this the candidate patch lands on
    the JUDGE as well, changing how outputs are scored rather than what produced them,
    and the run looks healthy while measuring nothing.
    """
    if variant is None:
        return None
    policy = parse_experiment_policy(policy_raw)
    if policy is None or policy.provider != provider:
        return None
    if policy.source_model is not None and _body_model(body) != policy.source_model:
        return None
    if policy.job_token is not None:
        # Addressed by URL, which is how the eval runner reaches us. An experiment id
        # appears in reports and is not a secret, so a token-scoped policy must not also
        # unlock on it.
        if job_token != policy.job_token:
            return None
    elif job_token is not None:
        return None
    return next((arm for arm in policy.arms if arm.variant == variant), None)


def parse_experiment_policy(raw: str | None) -> ExperimentPolicy | None:
    """Parse a control-plane experiment policy strictly; malformed state is inert.

    Variants must be distinct: with a duplicate, which arm served a request is
    unknowable, and an unknowable arm is a corrupted comparison rather than a near miss.
    """
    value = _object(raw)
    if value is None:
        return None
    allowed = {
        "experimentId",
        "jobToken",
        "provider",
        "callSiteId",
        "sourceModel",
        "arms",
        "providerKey",
    }
    if set(value) - allowed:
        return None
    experiment_id = _non_empty_str(value.get("experimentId"))
    provider = _non_empty_str(value.get("provider"))
    call_site_id = _non_empty_str(value.get("callSiteId"))
    if experiment_id is None or provider is None or call_site_id is None:
        return None
    job_token = value.get("jobToken")
    if job_token is not None and _non_empty_str(job_token) is None:
        return None
    source_model = value.get("sourceModel")
    if source_model is not None and _non_empty_str(source_model) is None:
        return None
    provider_key = value.get("providerKey")
    if provider_key is not None and _non_empty_str(provider_key) is None:
        return None

    raw_arms = value.get("arms")
    if not isinstance(raw_arms, list) or not raw_arms:
        return None
    arms: list[ExperimentArm] = []
    seen: set[str] = set()
    for entry in cast("list[object]", raw_arms):
        if not isinstance(entry, dict):
            return None
        fields = cast("dict[str, object]", entry)
        if set(fields) - {"variant", "patch"}:
            return None
        name = _non_empty_str(fields.get("variant"))
        patch = fields.get("patch")
        if name is None or name in seen or not isinstance(patch, dict):
            return None
        typed_patch = cast("dict[str, object]", patch)
        if not _valid_arm_patch(typed_patch):
            return None
        seen.add(name)
        arms.append(ExperimentArm(variant=name, patch=typed_patch))
    return ExperimentPolicy(
        experiment_id=experiment_id,
        provider=provider,
        call_site_id=call_site_id,
        arms=tuple(arms),
        job_token=cast("str | None", job_token),
        source_model=cast("str | None", source_model),
        provider_key=cast("str | None", provider_key),
    )


def apply_bounded_patch(provider: str, body: bytes, patch: dict[str, object]) -> bytes | None:
    """Apply only the three authorized levers, in the provider's own spelling.

    Returns ``None`` when the patch cannot be applied, which the caller reports as an
    unserved arm rather than falling back to the unpatched body silently.
    """
    parsed = _object(body.decode("utf-8", errors="replace"))
    if parsed is None or not _valid_patch(patch):
        return None

    # Gemini selects its model in the URL, not the JSON body. Adding a dead body field
    # would stamp a model that was never served, so the body-only slice refuses.
    if provider == "gemini" and patch.get("model") is not None:
        return None
    if patch.get("model") is not None:
        parsed["model"] = patch["model"]

    if provider in _OPENAI_LIKE:
        _apply_openai(parsed, patch)
    elif provider == "anthropic":
        _apply_anthropic(parsed, patch)
    else:
        _apply_gemini(parsed, patch)
    return json.dumps(parsed).encode()


def _apply_openai(body: dict[str, object], patch: dict[str, object]) -> None:
    effort = patch.get("reasoningEffort")
    if effort is not None:
        reasoning = body.get("reasoning")
        if isinstance(reasoning, dict):
            cast("dict[str, object]", reasoning)["effort"] = effort
        else:
            body["reasoning_effort"] = effort
    max_tokens = patch.get("maxTokens")
    if max_tokens is not None:
        key = "max_completion_tokens" if "max_completion_tokens" in body else "max_tokens"
        body[key] = max_tokens


def _apply_anthropic(body: dict[str, object], patch: dict[str, object]) -> None:
    effort = patch.get("reasoningEffort")
    if effort is not None:
        existing = body.get("output_config")
        output = cast("dict[str, object]", existing) if isinstance(existing, dict) else {}
        output["effort"] = effort
        body["output_config"] = output
    max_tokens = patch.get("maxTokens")
    if max_tokens is not None:
        body["max_tokens"] = max_tokens


def _apply_gemini(body: dict[str, object], patch: dict[str, object]) -> None:
    existing = body.get("generationConfig")
    generation = cast("dict[str, object]", existing) if isinstance(existing, dict) else {}
    effort = patch.get("reasoningEffort")
    if effort is not None:
        current = generation.get("thinkingConfig")
        thinking = cast("dict[str, object]", current) if isinstance(current, dict) else {}
        thinking["thinkingLevel"] = effort
        generation["thinkingConfig"] = thinking
    max_tokens = patch.get("maxTokens")
    if max_tokens is not None:
        generation["maxOutputTokens"] = max_tokens
    if generation:
        body["generationConfig"] = generation


def config_identity(provider: str, body: bytes) -> str | None:
    """A stable hash of the request-local configuration, for reporting what was served.

    Conversation messages are deliberately excluded: this is a raw system-content
    identity, not a learned template identity, and learning slots across requests
    belongs in a stateful layer rather than in a proxy.
    """
    parsed = _object(body.decode("utf-8", errors="replace"))
    if parsed is None:
        return None
    system = _system_configuration(provider, parsed)
    tools: object = parsed.get("tools") or parsed.get("functions") or []
    params = {key: parsed.get(key) for key in ("model", "max_tokens", "thinking", "output_config")}
    material = json.dumps([provider, system, tools, params], sort_keys=True, default=str)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _system_configuration(provider: str, body: dict[str, object]) -> object:
    if provider == "anthropic":
        return body.get("system")
    if provider == "gemini":
        return body.get("systemInstruction") or body.get("system_instruction")
    messages = body.get("messages")
    if not isinstance(messages, list):
        return None
    selected: list[object] = [
        message
        for message in cast("list[object]", messages)
        if isinstance(message, dict)
        and cast("dict[str, object]", message).get("role") in {"system", "developer"}
    ]
    return selected


def _valid_arm_patch(patch: dict[str, object]) -> bool:
    """An arm's patch may be EMPTY: the incumbent serves the host's own configuration."""
    if set(patch) - _LEVERS:
        return False
    return _valid_patch(patch) if _has_lever(patch) else not patch


def _valid_patch(patch: dict[str, object]) -> bool:
    if set(patch) - _LEVERS:
        return False
    model = patch.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        return False
    effort = patch.get("reasoningEffort")
    if effort is not None and (not isinstance(effort, str) or not effort.strip()):
        return False
    max_tokens = patch.get("maxTokens")
    if max_tokens is not None and (not isinstance(max_tokens, int) or max_tokens <= 0):
        return False
    return _has_lever(patch)


def _has_lever(patch: dict[str, object]) -> bool:
    return any(patch.get(name) is not None for name in _LEVERS)


def _body_model(body: bytes) -> str | None:
    parsed = _object(body.decode("utf-8", errors="replace"))
    model = parsed.get("model") if parsed is not None else None
    return model if isinstance(model, str) else None


def _non_empty_str(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _object(raw: str | None) -> dict[str, object] | None:
    if not raw:
        return None
    try:
        parsed: object = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return cast("dict[str, object]", parsed) if isinstance(parsed, dict) else None


# How each provider expects its credential. A key attached under the wrong header is
# not authentication, it is a leak into a field the provider will happily log.
_AUTH_HEADER: Final[Mapping[str, str]] = {
    "anthropic": "x-api-key",
    "gemini": "x-goog-api-key",
    "openai": "authorization",
    "deepseek": "authorization",
    "openrouter": "authorization",
}

# Headers that already carry a credential. If the caller sent one, nothing is injected:
# they are paying, and silently replacing their key would change whose bill this lands
# on and whose rate limit it consumes.
_EXISTING_AUTH: Final[frozenset[str]] = frozenset(
    {"authorization", "x-api-key", "x-goog-api-key", "api-key"}
)


def _carries_real_credential(present: Iterable[tuple[str, str]]) -> bool:
    """Whether the caller sent a credential of their own, placeholders aside."""
    for name, value in present:
        if name.lower() in _EXISTING_AUTH and not is_managed_placeholder(value):
            return True
    return False


def injected_auth_header(
    policy: ExperimentPolicy | None,
    *,
    job_token: str | None,
    provider: str,
    present: Iterable[tuple[str, str]],
    enforcement_enabled: bool,
) -> tuple[str, str] | None:
    """The credential header to attach for this arm request, or ``None``.

    A hosted eval runs in a sandbox that holds no credentials, so the gateway attaches
    the customer's own key on their behalf. Every condition below is a reason NOT to,
    and each closes a different way that could go wrong:

    * **Enforcement is off.** THE one that costs money. Without enforcement the gateway
      will not rewrite the model, so both arms serve the incumbent — and attaching a key
      anyway would buy a full experiment's worth of provider calls to produce a flawless
      parity that means nothing. The only reason to attach a credential is to serve an
      arm; a gateway that is not serving arms must not spend on them.
    * **No policy, or no key in it.** The ordinary deployment. Nothing is attached and
      the caller's own headers go up untouched.
    * **The job token does not match.** THE important one. The token is what proves this
      request belongs to the experiment the key was published for; without this check a
      guessed URL path would be handed a customer's provider key. Compared in constant
      time, because it is a secret being compared to attacker-supplied input.
    * **The provider does not match.** A key for one provider sent to another is a
      credential disclosed to a party that was never meant to see it.
    * **The caller already sent a REAL credential.** They are paying; replacing their
      key would move the bill and the rate limit somewhere they did not choose. The
      managed placeholder is the exception and the whole reason it exists: a sandbox
      sends it because most SDKs refuse to make a request with no key set at all, and
      it is recognised here and swapped for the customer's own.
    """
    if not enforcement_enabled:
        return None
    if policy is None or policy.provider_key is None:
        return None
    if policy.job_token is None or job_token is None:
        return None
    if not hmac.compare_digest(policy.job_token, job_token):
        return None
    if policy.provider != provider:
        return None
    if _carries_real_credential(present):
        return None

    header = _AUTH_HEADER.get(provider)
    if header is None:
        # An unknown provider gets nothing rather than a guess: the wrong header is a
        # leak, not a failed request.
        return None
    value = f"Bearer {policy.provider_key}" if header == "authorization" else policy.provider_key
    return header, value
