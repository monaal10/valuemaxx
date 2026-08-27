"""The valuemaxx capture gateway — an observe-only reverse proxy for LLM providers.

Three invariants, in priority order:

1. **Never break the caller.** Any failure in our own logic falls back to a plain
   passthrough with capture disabled. Losing a span is acceptable; losing a
   customer's request is not.
2. **Never change the request by default.** ``x-vmx-*`` headers are stripped and
   everything else is forwarded verbatim.
3. **Never delay the response.** The response body streams to the client
   untouched; capture and reporting happen alongside and after it.
"""

from __future__ import annotations

from valuemaxx.gateway.capture import (
    DeepSeekStreamAccumulator,
    GeminiStreamAccumulator,
    Provider,
    StreamAccumulator,
    fold_sse_chunk,
    new_accumulator,
    observe_non_streaming,
    read_inline_cost,
    requested_stream_usage,
)

__all__ = [
    "DeepSeekStreamAccumulator",
    "GeminiStreamAccumulator",
    "Provider",
    "StreamAccumulator",
    "fold_sse_chunk",
    "new_accumulator",
    "observe_non_streaming",
    "read_inline_cost",
    "requested_stream_usage",
]
