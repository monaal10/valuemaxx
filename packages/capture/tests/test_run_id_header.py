"""The T1 header stamp: ambient run scope reaches a proxied call without hand-threading.

``run()`` binds a run id for in-process capture, but a call PROXIED through the gateway
carries its run id in an HTTP header — and until this existed the host had to thread
that header through every call site by hand, which meant ``run()`` did nothing at all
on the gateway path, the path we recommend. Same wrapt mechanism as the T2 baggage
stamp, one header instead of a merged W3C list.
"""

from __future__ import annotations

import sys
import types
from typing import TYPE_CHECKING, cast

import pytest
from valuemaxx.capture.instrument.header import install_run_id_header
from valuemaxx.core.context import active_run_id
from valuemaxx.core.ids import RunId
from valuemaxx.core.wire import RUN_ID_HEADER

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def http_like() -> Iterator[types.ModuleType]:
    """A throwaway http client whose ``request`` echoes its kwargs (incl. headers)."""
    mod = types.ModuleType("header_http_like")

    class Client:
        @staticmethod
        def request(**kwargs: object) -> dict[str, object]:
            return {"received_kwargs": kwargs}

    mod.Client = Client  # type: ignore[attr-defined]
    sys.modules["header_http_like"] = mod
    yield mod
    sys.modules.pop("header_http_like", None)


def _headers(result: dict[str, object]) -> dict[str, str]:
    kwargs = result["received_kwargs"]
    assert isinstance(kwargs, dict)
    headers: object = cast("dict[str, object]", kwargs).get("headers", {})
    assert isinstance(headers, dict)
    return cast("dict[str, str]", headers)


def test_stamps_the_active_run_id_onto_the_gateway_header(http_like: types.ModuleType) -> None:
    """test_stamps_the_active_run_id_onto_the_gateway_header: run() reaches a proxied call."""
    install_run_id_header(["header_http_like.Client.request"])
    token = active_run_id.set(RunId("run_abc"))
    try:
        result = http_like.Client.request(url="https://gw.valuemaxx.dev/openai/v1")
    finally:
        active_run_id.reset(token)
    assert _headers(result)[RUN_ID_HEADER] == "run_abc"


def test_no_ambient_run_leaves_the_call_untouched(http_like: types.ModuleType) -> None:
    """test_no_ambient_run_leaves_the_call_untouched: no run, no header added."""
    install_run_id_header(["header_http_like.Client.request"])
    result = http_like.Client.request(url="https://gw.valuemaxx.dev/openai/v1")
    kwargs = result["received_kwargs"]
    assert isinstance(kwargs, dict)
    assert "headers" not in cast("dict[str, object]", kwargs)


def test_existing_headers_survive_and_the_callers_dict_is_not_mutated(
    http_like: types.ModuleType,
) -> None:
    """test_existing_headers_survive_and_the_callers_dict_is_not_mutated: copy-on-write.

    Mutating the host's own dict would leak our header onto every later request that
    reuses it — including ones made outside any run scope, which would bind a call to
    a run that had already ended.
    """
    install_run_id_header(["header_http_like.Client.request"])
    caller_headers: dict[str, str] = {"authorization": "Bearer sk-host"}
    token = active_run_id.set(RunId("run_xyz"))
    try:
        result = http_like.Client.request(url="https://gw/v1", headers=caller_headers)
    finally:
        active_run_id.reset(token)
    sent = _headers(result)
    assert sent["authorization"] == "Bearer sk-host"
    assert sent[RUN_ID_HEADER] == "run_xyz"
    assert caller_headers == {"authorization": "Bearer sk-host"}


def test_a_host_supplied_run_id_header_wins(http_like: types.ModuleType) -> None:
    """test_a_host_supplied_run_id_header_wins: an explicit header is never overwritten.

    A host that set the header itself has said something more specific than the ambient
    scope knows. Overwriting it would silently rebind their call.
    """
    install_run_id_header(["header_http_like.Client.request"])
    token = active_run_id.set(RunId("run_ambient"))
    try:
        result = http_like.Client.request(
            url="https://gw/v1", headers={RUN_ID_HEADER: "run_explicit"}
        )
    finally:
        active_run_id.reset(token)
    assert _headers(result)[RUN_ID_HEADER] == "run_explicit"


def test_an_unresolvable_target_is_reported_never_silent() -> None:
    """test_an_unresolvable_target_is_reported_never_silent: a bad target is named back."""
    report = install_run_id_header(["nonexistent_module.Thing.method"])
    assert report.unresolved == ("nonexistent_module.Thing.method",)
    assert report.installed == ()
