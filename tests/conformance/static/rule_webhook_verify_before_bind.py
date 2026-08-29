"""webhook_verify_before_bind — only a verifier may vouch for a webhook body (GREEN).

:func:`valuemaxx.outcomes.webhook.bind_and_emit` parses attacker-shaped JSON, so it
must be unreachable with bytes nobody checked. It takes a :class:`VerifiedBody`, and
that type's constructor refuses anything but a module-private witness, so the ordering
`receive_webhook` used to guarantee by being ONE function now lives in the type system.

The one seam where that rests on a human is :func:`verified_by`, which exists because
Path B verifies with the provider's own scheme — Stripe signs ``timestamp.payload``,
which the HMAC-over-the-body check in this module would reject on every genuine
delivery. A call to it is a claim that verification just happened.

``flags_violation`` flags source that reaches past the seam: constructing a
``VerifiedBody`` directly, or importing the private witness out of the module that
owns it. Both are ways to hand unverified bytes to the binder while still typechecking.
"""

from __future__ import annotations

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind

_OWNER = REPO_ROOT / "packages/outcomes/src/valuemaxx/outcomes/webhook.py"

_SEARCHED = (
    REPO_ROOT / "packages",
    REPO_ROOT / "apps",
)


def _forges_a_verified_body(source: str) -> bool:
    """True if this source manufactures a VerifiedBody instead of earning one."""
    return "VerifiedBody(" in source or "_VERIFIED" in source


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    return _forges_a_verified_body(subject)


def _negative_fixture() -> object:
    # Typechecks, binds unverified bytes: exactly the call this rule exists to forbid.
    return (
        "from valuemaxx.outcomes.webhook import VerifiedBody, _VERIFIED, bind_and_emit\n"
        "bind_and_emit(VerifiedBody(_VERIFIED, source='stripe', body=hostile_bytes))\n"
    )


def _foundation_subject() -> object:
    # A real caller of the binding half: it goes through the seam, so it stays clean.
    return (
        "from valuemaxx.outcomes.webhook import bind_and_emit, verified_by\n"
        "bind_and_emit(verified_by(connection.provider, body), rule=rule)\n"
    )


def offenders() -> list[str]:
    """Every file outside the owning module that forges a VerifiedBody (live check).

    Returns repo-relative paths, and should be empty. The owning module is excluded
    because it is where the witness and both verifiers live.
    """
    found: list[str] = []
    for root in _SEARCHED:
        for path in root.rglob("*.py"):
            if path == _OWNER or "/tests/" in path.as_posix():
                continue
            if _forges_a_verified_body(path.read_text(encoding="utf-8")):
                found.append(path.relative_to(REPO_ROOT).as_posix())
    return sorted(found)


RULE = Rule(
    name="webhook_verify_before_bind",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="PATH-B-CONNECTIONS",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
