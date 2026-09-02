"""``init(run_id_header_targets=...)`` makes ``run()`` mean something on the proxy path.

The gateway path is the recommended integration, and until this existed ``run()`` did
nothing on it: the run id lived in a contextvar only the in-process capture patch read,
so a host proxying its calls had to set ``x-vmx-run-id`` by hand at every call site.
These assert the wiring, not the stamp — the stamp itself is covered in
``packages/capture/tests/test_run_id_header.py``.
"""

from __future__ import annotations

import sys
import types
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
from valuemaxx.core.context import active_run_id
from valuemaxx.core.ids import RunId, TenantId
from valuemaxx.core.wire import RUN_ID_HEADER
from valuemaxx.sdk import init

if TYPE_CHECKING:
    from collections.abc import Iterator


def _tenant() -> TenantId:
    return TenantId(uuid4())


@pytest.fixture
def proxied() -> Iterator[types.ModuleType]:
    """A throwaway client standing in for one pointed at the gateway."""
    mod = types.ModuleType("proxied_client")

    class Client:
        @staticmethod
        def request(**kwargs: object) -> dict[str, object]:
            return {"received_kwargs": kwargs}

    mod.Client = Client  # type: ignore[attr-defined]
    sys.modules["proxied_client"] = mod
    yield mod
    sys.modules.pop("proxied_client", None)


def _init(targets: list[str]) -> object:
    return init(
        tenant_id=_tenant(),
        ingest_key="k",
        endpoint="https://gw.valuemaxx.dev",
        run_id_header_targets=targets,
    )


def test_init_installs_the_header_stamp(proxied: types.ModuleType) -> None:
    """test_init_installs_the_header_stamp: a run() block reaches a proxied call."""
    _init(["proxied_client.Client.request"])
    token = active_run_id.set(RunId("run_from_init"))
    try:
        result = proxied.Client.request(url="https://gw.valuemaxx.dev/openai/v1")
    finally:
        active_run_id.reset(token)
    kwargs = cast("dict[str, object]", result["received_kwargs"])
    headers = cast("dict[str, str]", kwargs["headers"])
    assert headers[RUN_ID_HEADER] == "run_from_init"


def test_an_unresolvable_target_becomes_a_warning_never_a_raise() -> None:
    """test_an_unresolvable_target_becomes_a_warning_never_a_raise: init stays fail-open.

    A host that mistypes a target must still boot. The failure is reported in the
    warnings, because a run id that silently never reaches the gateway is the exact
    silent-denominator problem this product exists to prevent.
    """
    result = _init(["nonexistent_module.Client.request"])
    warnings = cast("tuple[str, ...]", getattr(result, "warnings"))  # noqa: B009
    assert any("nonexistent_module.Client.request" in w for w in warnings)


def test_no_targets_installs_nothing() -> None:
    """test_no_targets_installs_nothing: the stamp is opt-in, like baggage and injection."""
    result = _init([])
    warnings = cast("tuple[str, ...]", getattr(result, "warnings"))  # noqa: B009
    assert not [w for w in warnings if "run_id header" in w]
