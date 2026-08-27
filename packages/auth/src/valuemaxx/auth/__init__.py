"""Resolving an authenticated principal from a session or an ingest key.

The domain type (:class:`~valuemaxx.core.auth.Principal`) lives in ``core`` like every
other domain type; this package holds only the mechanics of earning one.
"""

from __future__ import annotations

from valuemaxx.auth.neon import NeonAuthSessionVerifier, SessionRow
from valuemaxx.auth.port import SessionVerifier

__all__ = [
    "NeonAuthSessionVerifier",
    "SessionRow",
    "SessionVerifier",
]
