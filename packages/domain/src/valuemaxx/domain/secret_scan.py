"""Finding secret-shaped tokens in text, and refusing to pass them on.

In `domain` because two callers need exactly one copy and NEITHER may publish it: the
onboarding scanner, which redacts before writing a proposal, and the eval-bundle upload,
which refuses a suite carrying a credential. `domain` is backend-only and absent from the
published wheel by construction, which is what makes this the right home — the same move
into `core` would have shipped these heuristics to every customer.

The refusal is the point, and it is not redaction. A suite we quietly edited is not the
customer's suite, and every result it produced afterwards would describe code they never
wrote. So the upload names the file and stops.
"""

from __future__ import annotations

import math
import re
from typing import Final

from valuemaxx.core.errors import AtmError


class SecretEncounteredError(AtmError):
    """A secret-shaped token reached an output that must never carry a secret."""


REDACTION_PLACEHOLDER: Final[str] = "[REDACTED]"

# Secret-shaped token patterns (as regex SOURCE strings so both Python `re` and JS RegExp
# consume the identical patterns). Order matters: the admin key pattern is first so it wins
# over the generic sk-ant one. Kept ASCII/portable so the two engines agree.
REDACT_PREFIX_PATTERNS: Final[tuple[str, ...]] = (
    r"sk-ant-admin\d{2}-[A-Za-z0-9_-]{6,}",  # Anthropic admin key
    r"sk-ant-[A-Za-z0-9_-]{6,}",  # Anthropic API key
    r"sk-[A-Za-z0-9_-]{16,}",  # OpenAI-style API key
    r"AKIA[0-9A-Z]{16}",  # AWS access key id
    r"Bearer\s+[A-Za-z0-9._\-]{16,}",  # Authorization bearer token
)
# The secret-named-identifier alternation used in the assignment-form pattern.
REDACT_SECRET_NAME_ALT: Final[str] = (
    r"api[_-]?key|secret|password|passwd|token"
    r"|auth[_-]?token|access[_-]?key|client[_-]?secret"
)
# High-entropy blob detection: a long unbroken credential-ish run, scrubbed only if its
# Shannon entropy (bits/char) meets the threshold (so real prose/code is never scrubbed).
#
# `/` is deliberately EXCLUDED from the character class. With it, a long file path is one
# unbroken 40+ char run — `src/workflows/complete-submission/steps/capture-and-store/index`
# scores 4.16 bits and was scrubbed to `[REDACTED]`, destroying the `match_target` of every
# rule in a deeply-nested repo (1,554 rules on one real scan). Entropy alone cannot separate
# these: English prose and kebab-case paths both sit near 4.0-4.5 bits, ABOVE the threshold.
# Excluding the path separator is what makes a path decompose into short segments that never
# reach the 40-char minimum, while real secrets (`sk-ant-…`, `ghp_…`, base64 blobs) still
# match as one run. AWS keys and JWTs are covered by REDACT_PREFIX_PATTERNS regardless.
REDACT_HIGH_ENTROPY_PATTERN: Final[str] = r"[A-Za-z0-9+=_-]{40,}"
REDACT_HIGH_ENTROPY_BITS: Final[float] = 3.5


_PREFIX_PATTERNS: Final[tuple[re.Pattern[str], ...]] = tuple(
    re.compile(p) for p in REDACT_PREFIX_PATTERNS
)

# Assignment form: a secret-named identifier set to a non-trivial value, e.g.
# ``API_KEY = "..."`` / ``password='...'`` / ``auth_token: ...``. Captures the
# value side (group ``val``) so we redact the secret, not the whole assignment.
_ASSIGNMENT_PATTERN: Final[re.Pattern[str]] = re.compile(
    rf"(?i)\b(?:{REDACT_SECRET_NAME_ALT})\b\s*[:=]\s*"
    rf"(?P<val>(?:\"[^\"]{{6,}}\"|'[^']{{6,}}'|[^\s'\"]{{6,}}))",
)

# A long unbroken run of base64/credential-ish characters with no whitespace.
# Real prose and code break into short whitespace-separated tokens, so this fires
# only on credential-like blobs.
_HIGH_ENTROPY_TOKEN: Final[re.Pattern[str]] = re.compile(REDACT_HIGH_ENTROPY_PATTERN)
_HIGH_ENTROPY_BITS: Final[float] = REDACT_HIGH_ENTROPY_BITS


def _shannon_entropy(token: str) -> float:
    """Bits-per-character Shannon entropy of ``token`` (0.0 for an empty string)."""
    if not token:
        return 0.0
    counts: dict[str, int] = {}
    for char in token:
        counts[char] = counts.get(char, 0) + 1
    length = len(token)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _is_high_entropy_secret(token: str) -> bool:
    """True iff ``token`` is a long, high-entropy, multi-class credential blob."""
    if len(token) < 40:
        return False
    has_upper = any(c.isupper() for c in token)
    has_lower = any(c.islower() for c in token)
    has_digit = any(c.isdigit() for c in token)
    # Require mixed character classes — a long lowercase word is not a credential.
    if not (has_upper and has_lower and has_digit):
        return False
    return _shannon_entropy(token) >= _HIGH_ENTROPY_BITS


def _high_entropy_spans(text: str) -> list[tuple[int, int]]:
    """The (start, end) spans of high-entropy credential blobs in ``text``."""
    return [
        m.span() for m in _HIGH_ENTROPY_TOKEN.finditer(text) if _is_high_entropy_secret(m.group(0))
    ]


def contains_secret(text: str) -> bool:
    """Return True iff ``text`` contains a secret-shaped token."""
    if any(pattern.search(text) for pattern in _PREFIX_PATTERNS):
        return True
    if _ASSIGNMENT_PATTERN.search(text):
        return True
    return bool(_high_entropy_spans(text))


def redact(text: str) -> str:
    """Return ``text`` with every secret-shaped token replaced by the placeholder.

    Idempotent: redacting already-redacted text is a no-op (the placeholder is not
    itself secret-shaped). Clean text is returned unchanged.
    """
    cleaned = text
    for pattern in _PREFIX_PATTERNS:
        cleaned = pattern.sub(REDACTION_PLACEHOLDER, cleaned)
    cleaned = _ASSIGNMENT_PATTERN.sub(
        lambda m: m.group(0).replace(m.group("val"), REDACTION_PLACEHOLDER), cleaned
    )
    # High-entropy blobs: redact right-to-left so earlier spans keep their offsets.
    for start, end in reversed(_high_entropy_spans(cleaned)):
        cleaned = cleaned[:start] + REDACTION_PLACEHOLDER + cleaned[end:]
    return cleaned


def assert_no_secret(text: str) -> None:
    """Raise :class:`SecretEncounteredError` if ``text`` still contains a secret.

    This is the final gate before a string is written to a proposal/diff/PR/log.
    Callers that can recover should :func:`redact` first; this asserts the invariant.
    """
    if contains_secret(text):
        raise SecretEncounteredError(
            "a secret-shaped token reached an output that must never carry a secret"
        )


__all__ = [
    "REDACTION_PLACEHOLDER",
    "assert_no_secret",
    "contains_secret",
    "redact",
]
