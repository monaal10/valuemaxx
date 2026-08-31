"""The token that authorizes the gateway to serve one arm of one experiment.

It is DERIVED from a server-side secret and the job id, never stored. Two things follow
from that, and both are the reason for it:

* We can hand the token back to a customer's CI at exchange time — after their OIDC
  token is verified — without ever having kept it. Only its SHA-256 lives in the
  database, as the index a presented token resolves through.
* Read access to the job table is not enough to serve yourself a candidate
  configuration. Forging a token needs the secret, which lives in the environment
  alongside the provider-key master key and never in a row.

Rotating the secret invalidates every outstanding token at once, which is the correct
behaviour for a credential you suspect: in-flight jobs fail closed and are re-dispatched
rather than continuing on a token you no longer trust.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Final

# Short enough to guess offline is short enough to forge every job's token, so the
# secret is refused rather than used. Matches the floor on other minted credentials.
_MIN_SECRET_LENGTH: Final[int] = 32


def derive_job_token(*, secret: str, job_id: str) -> str:
    """Return the arm-serving token for ``job_id``.

    The output is base64url without padding, so it is a legal gateway path segment —
    the arm address refuses anything that is not a plain identifier, which is also what
    keeps path traversal unrepresentable.

    Raises:
        ValueError: the secret is too short to be worth having.
    """
    if len(secret) < _MIN_SECRET_LENGTH:
        raise ValueError(
            f"job-token secret must be at least {_MIN_SECRET_LENGTH} characters; "
            "a guessable secret forges every job's token"
        )
    digest = hmac.new(secret.encode("utf-8"), job_id.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def job_token_hash(token: str) -> str:
    """Return the SHA-256 of a job token — the only form that is ever persisted."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


__all__ = ["derive_job_token", "job_token_hash"]
