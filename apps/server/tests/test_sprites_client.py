"""The Sprites client — and the order it must do things in."""

from __future__ import annotations

import json

import pytest
from valuemaxx.eval.sandbox import SandboxLaunchRequest
from valuemaxx.server.sprites import SpritesClient, SpritesError

_POLICY: dict[str, object] = {"rules": [{"domain": "*", "action": "deny"}]}


def _request(**over: object) -> SandboxLaunchRequest:
    kwargs: dict[str, object] = {
        "sprite": "acme-filter-content",
        "checkpoint": "v7",
        "command": ("bun", "run", "eval"),
        "env": {"ANTHROPIC_BASE_URL": "https://gw/x/t/candidate/anthropic"},
        "network_policy": _POLICY,
        "timeout_seconds": 600,
    }
    kwargs.update(over)
    return SandboxLaunchRequest(**kwargs)  # type: ignore[arg-type]


class _Http:
    """Records the calls in order and replays canned bodies."""

    def __init__(self, *, exec_body: str | None = None, fail: str | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.exec_body = (
            exec_body
            if exec_body is not None
            else json.dumps({"exit_code": 0, "stdout": "", "stderr": ""})
        )
        self.fail = fail

    def request(self, method: str, path: str, body: object = None) -> str:
        del body
        self.calls.append((method, path.split("?")[0]))
        if self.fail is not None and self.fail in path:
            raise SpritesError(f"boom at {self.fail}")
        if path.endswith("/read") or "/fs/" in path:
            return json.dumps({"contents": "{}"})
        if "/exec" in path:
            return self.exec_body
        return "{}"

    def steps(self) -> list[str]:
        return [f"{m} {p}" for m, p in self.calls]


def test_the_policy_and_the_checkpoint_are_applied_before_the_command_runs() -> None:
    """Both orderings matter and both fail silently if reversed.

    Restoring after would run the suite against whatever the last run left behind.
    Applying the policy after would run it unrestricted - and Sprites has no
    default-deny, so "not yet applied" means "reaches everything".
    """
    http = _Http()
    SpritesClient(http=http).run(_request())

    steps = http.steps()
    policy = next(i for i, s in enumerate(steps) if s.endswith("/policy/network"))
    restore = next(i for i, s in enumerate(steps) if s.endswith("/restore"))
    execution = next(i for i, s in enumerate(steps) if s.endswith("/exec"))
    assert policy < execution
    assert restore < execution


def test_the_sandbox_is_left_hibernating_not_deleted() -> None:
    """One sprite per call site: deleting it would throw away the loaded suite."""
    http = _Http()
    SpritesClient(http=http).run(_request())
    assert not [s for s in http.steps() if s.startswith("DELETE")]


def test_the_command_output_file_is_read_back_from_the_sandbox() -> None:
    http = _Http()
    result = SpritesClient(http=http, output_path="out.json").run(_request())
    assert result.output == "{}"
    assert any("/fs/" in s or s.endswith("/read") for s in http.steps())


def test_a_nonzero_exit_is_reported_not_raised() -> None:
    """A broken suite is a non-result upstream, never an exception here."""
    http = _Http(exec_body=json.dumps({"exit_code": 3, "stdout": "", "stderr": "nope"}))
    result = SpritesClient(http=http).run(_request())
    assert result.exit_code == 3
    assert result.timed_out is False


def test_a_policy_that_will_not_apply_stops_the_run_before_it_starts() -> None:
    """Failing open here would run untrusted code with no egress restriction at all."""
    http = _Http(fail="/policy/network")
    with pytest.raises(SpritesError):
        SpritesClient(http=http).run(_request())
    assert not [s for s in http.steps() if s.endswith("/exec")]


def test_a_failed_restore_stops_the_run_too() -> None:
    """Otherwise the suite runs against whatever the previous run left behind."""
    http = _Http(fail="/restore")
    with pytest.raises(SpritesError):
        SpritesClient(http=http).run(_request())
    assert not [s for s in http.steps() if s.endswith("/exec")]
