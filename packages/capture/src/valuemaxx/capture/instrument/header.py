"""T1 — stamp the active run id onto the gateway header of an outbound proxied call.

A call routed through the capture gateway carries its run id in
:data:`~valuemaxx.core.wire.RUN_ID_HEADER`. Before this, the host had to set that
header at every call site by hand, which meant ``run()`` — the ambient scope that makes
binding ergonomic everywhere else — did nothing whatsoever on the gateway path, the
path we recommend. This closes that gap: wrap the client's request method once, and
every call inside a ``run()`` block carries its run id.

Sibling of :mod:`~valuemaxx.capture.instrument.baggage`, and deliberately the same
mechanism: T2 merges a W3C baggage member for a hop between the host's own services,
this sets one header for the hop to us.

Fails open in both directions. No ambient run leaves the call byte-identical, and an
unresolvable target is reported in :attr:`InjectionReport.unresolved` rather than
raising into a host that only wanted telemetry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import wrapt
from valuemaxx.capture.instrument.injection import InjectionReport
from valuemaxx.core.context import active_run_id
from valuemaxx.core.resolve import resolve_target
from valuemaxx.core.safelog import get_logger
from valuemaxx.core.wire import RUN_ID_HEADER

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from valuemaxx.core.ids import RunId

_logger = get_logger(__name__)

_HEADERS_KWARG = "headers"


def install_run_id_header(targets: Sequence[str]) -> InjectionReport:
    """Wrap each declared HTTP ``target`` to stamp the active run id onto the header.

    An unresolved ``target`` (not importable at init) is named in a startup warning and
    returned in :attr:`InjectionReport.unresolved` — the caller is never left guessing.
    """
    installed: list[str] = []
    unresolved: list[str] = []
    for target in targets:
        resolved = resolve_target(target)
        if resolved is None:
            _logger.warning(
                "run_id header target not importable at init "
                "(run_id will NOT reach the gateway): %s",
                target,
            )
            unresolved.append(target)
            continue
        wrapt.wrap_function_wrapper(resolved.module_name, resolved.attr_path, _wrapper)
        installed.append(target)
    return InjectionReport(installed=tuple(installed), unresolved=tuple(unresolved))


def _wrapper(
    wrapped: Callable[..., object],
    _instance: object,
    args: tuple[object, ...],
    kwargs: dict[str, object],
) -> object:
    run_id = active_run_id.get()
    if run_id is None:
        return wrapped(*args, **kwargs)
    return wrapped(*args, **_merge_header(kwargs, run_id))


def _merge_header(kwargs: dict[str, object], run_id: RunId) -> dict[str, object]:
    """Return a copy of ``kwargs`` with the run id stamped onto the gateway header.

    Copy-on-write: only the ``kwargs`` dict and its ``headers`` dict are copied. Mutating
    the host's own dict would leak the header onto every later request reusing it,
    including ones made outside any run scope — binding a call to a run that had ended.

    A header the host set itself is left alone. They have said something more specific
    than the ambient scope knows, and overwriting it would silently rebind their call.
    """
    root: dict[str, object] = dict(kwargs)
    headers = _shallow_copy_headers(root.get(_HEADERS_KWARG))
    headers.setdefault(RUN_ID_HEADER, str(run_id))
    root[_HEADERS_KWARG] = headers
    return root


def _shallow_copy_headers(headers: object) -> dict[str, object]:
    """Copy the headers kwarg into a fresh string-keyed dict (or a new empty one if absent)."""
    if isinstance(headers, dict):
        source = cast("dict[object, object]", headers)
        return {str(key): value for key, value in source.items()}
    return {}


__all__ = ["install_run_id_header"]
