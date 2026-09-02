"""What one LLM attempt looked like: usage plus the identity it was billed under.

The gateway builds this from the provider's own response on the way back through the
proxy. It stays provider-agnostic — the response parsing that produces it lives in
``terminal``/``otlp``, so a new provider changes the extractor and not this shape.

It lived in ``capture.patch`` while the SDK also captured in-process; that path is gone
and the gateway is the only producer, so it lives on its own rather than inside a module
named after a patch that no longer exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from valuemaxx.core.tokens import TokenVector


@dataclass(frozen=True, slots=True)
class AttemptObservation:
    """Usage and identity for one attempt. A retry yields one of these per attempt."""

    provider: str
    model: str
    tokens: TokenVector
    is_streaming: bool
    billing_uncertain_abort: bool = False
    provisioned_throughput: bool = False
    partial_recovered: bool = False


__all__ = ["AttemptObservation"]
