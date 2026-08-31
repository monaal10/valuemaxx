"""The token that authorizes serving one arm, and why it is derived not stored."""

from __future__ import annotations

import re

import pytest
from valuemaxx.eval.job_token import derive_job_token, job_token_hash

_SECRET = "s" * 40


def test_the_same_job_always_derives_the_same_token() -> None:
    """Derived, not stored: we can hand it back at exchange time without keeping it.

    Storing it would make read access to the job table enough to serve yourself a
    candidate configuration.
    """
    assert derive_job_token(secret=_SECRET, job_id="job_1") == derive_job_token(
        secret=_SECRET, job_id="job_1"
    )


def test_different_jobs_derive_different_tokens() -> None:
    assert derive_job_token(secret=_SECRET, job_id="job_1") != derive_job_token(
        secret=_SECRET, job_id="job_2"
    )


def test_a_different_secret_derives_a_different_token() -> None:
    """Rotating the secret invalidates every outstanding token, which is the point."""
    assert derive_job_token(secret=_SECRET, job_id="job_1") != derive_job_token(
        secret="t" * 40, job_id="job_1"
    )


def test_the_token_is_a_legal_url_segment() -> None:
    """It rides in the gateway path, which refuses anything but a plain identifier."""
    token = derive_job_token(secret=_SECRET, job_id="job_1")
    assert re.fullmatch(r"[A-Za-z0-9_-]+", token)
    assert len(token) >= 32


def test_a_weak_secret_is_refused_rather_than_used() -> None:
    """A short secret is guessable, and a guessed secret forges every job's token."""
    for weak in ("", "short"):
        with pytest.raises(ValueError, match="secret"):
            derive_job_token(secret=weak, job_id="job_1")


def test_the_hash_is_what_gets_stored() -> None:
    token = derive_job_token(secret=_SECRET, job_id="job_1")
    digest = job_token_hash(token)
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest != token
