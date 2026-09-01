"""The Sprites client — and the order it must do things in."""

from __future__ import annotations

import json
from typing import cast

import pytest
from typing_extensions import override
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


# --- loading an uploaded bundle ---------------------------------------------------------


class _LoadHttp:
    """Records the calls in order, with a canned checkpoint version."""

    def __init__(self, *, exec_exit: int = 0, missing_sprite: bool = False) -> None:
        self.calls: list[tuple[str, str, object]] = []
        self.exec_exit = exec_exit
        self.missing_sprite = missing_sprite

    def request(self, method: str, path: str, body: object = None) -> str:
        self.calls.append((method, path.split("?")[0], body))
        if method == "GET" and self.missing_sprite and "/fs/" not in path:
            raise SpritesError("no such sprite")
        if "/checkpoints" in path:
            return json.dumps({"version": "v3"})
        if "/exec" in path:
            return json.dumps({"exit_code": self.exec_exit})
        return "{}"

    def steps(self) -> list[str]:
        return [f"{method} {path}" for method, path, _ in self.calls]


def _bundle() -> tuple[object, dict[str, bytes]]:
    import hashlib
    from datetime import UTC, datetime
    from uuid import UUID

    from valuemaxx.core.eval import (
        EvalBaseUrlEnv,
        EvalBundleFile,
        EvalBundleManifest,
        EvalEgressTier,
        EvalOutputFormat,
        EvalRunnerSpec,
    )
    from valuemaxx.core.ids import TenantId

    contents = {"promptfooconfig.yaml": b"providers: []\n", "cases/a.yaml": b"x: 1\n"}
    manifest = EvalBundleManifest(
        tenant_id=TenantId(UUID("11111111-1111-1111-1111-111111111111")),
        call_site_id="cs_1",
        files=tuple(
            EvalBundleFile(path=p, size_bytes=len(b), sha256=hashlib.sha256(b).hexdigest())
            for p, b in sorted(contents.items())
        ),
        spec=EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=900,
        ),
        egress=EvalEgressTier.GATEWAY_ONLY,
        packed_at=datetime(2026, 9, 1, tzinfo=UTC),
    )
    return manifest, contents


def test_loading_writes_every_file_then_checkpoints() -> None:
    manifest, contents = _bundle()
    http = _LoadHttp()
    sprite, checkpoint = SpritesClient(http=http).load_bundle(manifest, contents)  # type: ignore[arg-type]

    assert checkpoint == "v3"
    assert sprite.startswith("vmx-")
    written = [p for m, p, _ in http.calls if m == "PUT"]
    assert any(p.endswith("promptfooconfig.yaml") for p in written)
    assert any(p.endswith("cases/a.yaml") for p in written)
    # The checkpoint is last: it must freeze a filesystem that is already complete.
    assert http.steps()[-1].endswith("/checkpoints")


def test_the_install_runs_under_the_build_policy_and_before_the_checkpoint() -> None:
    """Registries are reachable exactly once, while loading, and the checkpoint that
    follows is what makes every later run sealed."""
    manifest, contents = _bundle()
    http = _LoadHttp()
    SpritesClient(http=http).load_bundle(manifest, contents, install_command=["bun", "install"])  # type: ignore[arg-type]

    steps = http.steps()
    policy = next(i for i, s in enumerate(steps) if s.endswith("/policy/network"))
    exec_at = next(i for i, s in enumerate(steps) if s.endswith("/exec"))
    checkpoint = next(i for i, s in enumerate(steps) if s.endswith("/checkpoints"))
    assert policy < exec_at < checkpoint

    body = next(b for _, p, b in http.calls if p.endswith("/policy/network"))
    assert isinstance(body, dict)
    rules: object = cast("dict[str, object]", body)["rules"]
    assert isinstance(rules, list), rules
    entries = cast("list[object]", rules)
    assert {"domain": "registry.npmjs.org", "action": "allow"} in entries
    # Still an allowlist: the build policy widens what is reachable, it does not
    # remove the floor.
    assert entries[-1] == {"domain": "*", "action": "deny"}


def test_no_install_command_means_no_policy_call_at_all() -> None:
    """A suite with nothing to install never gets registries opened for it."""
    manifest, contents = _bundle()
    http = _LoadHttp()
    SpritesClient(http=http).load_bundle(manifest, contents)  # type: ignore[arg-type]
    assert not any("/policy/network" in s for s in http.steps())
    assert not any("/exec" in s for s in http.steps())


def test_a_failed_install_is_not_checkpointed() -> None:
    """Freezing a half-built suite would make every later run fail in a way that looks
    like a bad candidate rather than a bad load."""
    manifest, contents = _bundle()
    http = _LoadHttp(exec_exit=1)
    with pytest.raises(SpritesError, match="half-built"):
        SpritesClient(http=http).load_bundle(manifest, contents, install_command=["bun", "install"])  # type: ignore[arg-type]
    assert not any("/checkpoints" in s for s in http.steps())


def test_bytes_are_verified_before_a_sprite_is_touched() -> None:
    """A bundle that fails verification should cost nothing and leave nothing behind."""
    from valuemaxx.eval.bundle_load import BundleVerificationError

    manifest, contents = _bundle()
    tampered = dict(contents)
    tampered["cases/a.yaml"] = b"x: 999\n"
    http = _LoadHttp()
    with pytest.raises(BundleVerificationError):
        SpritesClient(http=http).load_bundle(manifest, tampered)  # type: ignore[arg-type]
    assert http.calls == []


def test_a_checkpoint_with_no_version_is_an_error() -> None:
    """Without a version there is nothing to pin an artifact to, and an unpinned
    artifact is the thing the contract exists to make unrepresentable."""

    class _NoVersion(_LoadHttp):
        @override
        def request(self, method: str, path: str, body: object = None) -> str:
            if "/checkpoints" in path:
                self.calls.append((method, path, body))
                return json.dumps({})
            return super().request(method, path, body)

    manifest, contents = _bundle()
    with pytest.raises(SpritesError, match="no version"):
        SpritesClient(http=_NoVersion()).load_bundle(manifest, contents)  # type: ignore[arg-type]


def test_a_new_call_site_gets_its_sprite_created() -> None:
    manifest, contents = _bundle()
    http = _LoadHttp(missing_sprite=True)
    sprite, _ = SpritesClient(http=http).load_bundle(manifest, contents)  # type: ignore[arg-type]
    assert ("POST", "/v1/sprites", {"name": sprite}) in http.calls


def test_an_existing_sprite_is_reused_rather_than_recreated() -> None:
    """One sprite per call site. Creating a second would throw away the loaded suite
    the checkpoint model depends on."""
    manifest, contents = _bundle()
    http = _LoadHttp()
    SpritesClient(http=http).load_bundle(manifest, contents)  # type: ignore[arg-type]
    assert ("POST", "/v1/sprites") not in [(m, p) for m, p, _ in http.calls]
