"""Secret redaction — re-exported from `domain`, where the one implementation lives.

The heuristics moved to :mod:`valuemaxx.domain.secret_scan` when the eval-bundle upload
needed them too. Two copies would be two things to keep right, and the one that drifted
would be the one deciding what we accept. `domain` is backend-only, so nothing here is
published.

Kept as a re-export rather than deleted so every caller and the onboarding error type
stay exactly as they were.
"""

from __future__ import annotations

from valuemaxx.domain.secret_scan import REDACTION_PLACEHOLDER, contains_secret, redact
from valuemaxx.onboarding.errors import SecretEncounteredError


def assert_no_secret(text: str) -> None:
    """Raise :class:`~valuemaxx.onboarding.errors.SecretEncounteredError` on a secret.

    Onboarding callers keep catching the onboarding error they always did; translating
    here is cheaper than making every one of them learn a second exception.
    """
    if contains_secret(text):
        raise SecretEncounteredError(
            "a secret-shaped token reached an output that must never carry a secret"
        )


__all__ = [
    "REDACTION_PLACEHOLDER",
    "SecretEncounteredError",
    "assert_no_secret",
    "contains_secret",
    "redact",
]
