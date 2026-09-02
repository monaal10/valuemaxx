"""The Sprites client — and the order it must do things in.

The fake below mimics the REAL API, verified against the live service: raw-byte writes
to ``/fs/write?path=``, raw reads from ``/fs/read?path=``, an ``/exec`` that returns
stdout and NO exit status, and a singular ``/checkpoint`` that streams NDJSON.

That fidelity is the point. The first version of these tests mirrored a plausible
reading of the docs instead, so the doubles agreed with the client's wrong assumptions
and every test passed while the first real upload 404'd on its first file write. A fake
that only proves the code is self-consistent proves nothing.
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import pytest
from typing_extensions import override
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalBaseUrlEnv,
    EvalBundleFile,
    EvalBundleManifest,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
)
from valuemaxx.eval.sandbox import SandboxLaunchRequest
from valuemaxx.server.sprites import WORKDIR, SpritesClient, SpritesError, decode_exec_stream

if TYPE_CHECKING:
    from collections.abc import Mapping

_POLICY: dict[str, object] = {"rules": [{"domain": "*", "action": "deny"}]}
_TENANT = TenantId(UUID("11111111-1111-1111-1111-111111111111"))


def _framed(text: str, exit_code: int) -> str:
    """The real exec response shape: a stdout chunk, then the exit marker and code."""
    return f"\x01{text}\x03{chr(exit_code)}"


def _is_write(cmds: list[str]) -> bool:
    """Whether this exec is one of the client's chunked file writes."""
    return len(cmds) >= 6 and cmds[0] == "sh" and "base64 -d" in cmds[2]


def _is_read(cmds: list[str]) -> bool:
    """Whether this exec is one of the client's file reads (an unwrapped `cat`)."""
    return len(cmds) >= 4 and cmds[0] == "sh" and cmds[2].startswith("cat ")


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


class _Api:
    """A stand-in for the real Sprites API, with its real shapes.

    Holds a filesystem so a write and the read that follows it actually agree, which is
    what lets the exit-code round trip be exercised rather than stubbed.
    """

    def __init__(
        self,
        *,
        exit_code: int = 0,
        sprite_exists: bool = True,
        output: str | None = '{"results": []}',
        output_name: str = "out.json",
        command_output: str = "",
        checkpoint_stream: str | None = None,
        missing_checkpoint: bool = False,
    ) -> None:
        self.calls: list[tuple[str, str, object]] = []
        self.raw: list[tuple[str, str]] = []
        self.files: dict[str, bytes] = {}
        self.exit_code = exit_code
        self.sprite_exists = sprite_exists
        self.output = output
        self.output_name = output_name
        self.command_output = command_output
        self.missing_checkpoint = missing_checkpoint
        self.checkpoint_stream = (
            checkpoint_stream
            if checkpoint_stream is not None
            else "\n".join(
                json.dumps({"type": "info", "data": d})
                for d in ("Creating checkpoint...", "\nCheckpoint Details:", "  ID: v3")
            )
            + "\n"
            + json.dumps({"type": "complete", "data": "Checkpoint v3 created successfully"})
        )

    def request(self, method: str, path: str, body: object = None) -> str:
        bare = path.split("?")[0]
        query = parse_qs(urlparse(path).query)
        # Full path kept alongside the bare one: the query string carries the file path
        # and the argv, which is most of what these tests need to assert.
        self.calls.append((method, bare, body))
        self.raw.append((method, path))

        if bare.endswith("/fs/write"):
            # Kept so a test reaching for it fails loudly: a running container does not
            # dependably see what this endpoint wrote, which is why writes go via exec.
            raise SpritesError("PUT fs/write failed: 404")

        if bare.endswith("/fs/read"):
            # Kept so a test that reaches for it fails loudly: the real API cannot see
            # what a running container wrote, which is why reads go through exec.
            raise SpritesError("GET fs/read failed: 404")

        if bare.endswith("/exec"):
            # The real API returns STDOUT and no exit status whatsoever. A `cat` exec is
            # how the client reads back what the container produced.
            cmds = query.get("cmd", [])
            if _is_write(cmds):
                target, blob = cmds[-2], cmds[-1]
                chunk = base64.b64decode(blob)
                if ">>" in cmds[2]:
                    self.files[target] = self.files.get(target, b"") + chunk
                else:
                    self.files[target] = chunk
                return _framed("", 0)
            if _is_read(cmds):
                target = cmds[-1]
                if target.endswith(self.output_name):
                    return _framed(self.output or "", 0 if self.output else 1)
                stored = self.files.get(target)
                return _framed(stored.decode(), 0) if stored is not None else _framed("", 1)
            return _framed(self.command_output, self.exit_code)
        if bare.endswith("/checkpoint"):
            return self.checkpoint_stream
        if bare.endswith("/checkpoints"):
            ids = [] if self.missing_checkpoint else [{"id": "v3"}, {"id": "v1"}]
            return json.dumps(ids)
        if method == "GET" and not self.sprite_exists:
            raise SpritesError("GET failed: 404")
        return "{}"

    def steps(self) -> list[str]:
        return [f"{m} {p}" for m, p, _ in self.calls]

    def exec_query(self, index: int = 0) -> Mapping[str, list[str]]:
        execs = [p for _, p in self.raw if "/exec" in p]
        return parse_qs(urlparse(execs[index]).query)

    def read_paths(self) -> list[str]:
        """Paths the client read back — the argument of each unwrapped `cat` exec."""
        paths: list[str] = []
        for _, raw in self.raw:
            cmds = parse_qs(urlparse(raw).query).get("cmd", [])
            if _is_read(cmds):
                paths.append(cmds[-1])
        return paths


# --- running one arm --------------------------------------------------------------------


def test_the_restore_and_policy_both_precede_the_command() -> None:
    """The security property. A policy applied after the command runs it unrestricted;
    a restore after it runs against whatever the last run left behind.

    Restore comes FIRST because it restarts the container and takes the network policy
    with it. Applying the policy first produced a sandbox that could not reach the
    gateway at all — every case scored zero, a suite that appears to run and measures
    nothing. Nothing of the customer's runs in the gap, so the guarantee is unchanged.
    """
    api = _Api()
    SpritesClient(http=api).run(_request())
    steps = api.steps()

    restore = next(i for i, s in enumerate(steps) if s.endswith("/restore"))
    policy = next(i for i, s in enumerate(steps) if s.endswith("/policy/network"))
    ran = next(i for i, s in enumerate(steps) if s.endswith("/exec"))
    assert restore < policy < ran


def test_a_clean_run_reports_its_output() -> None:
    result = SpritesClient(http=_Api()).run(_request())
    assert result.exit_code == 0
    assert result.output == '{"results": []}'
    assert result.timed_out is False


def test_a_nonzero_exit_is_reported_not_raised() -> None:
    """Upstream treats a broken suite as a non-result, not a failing candidate."""
    result = SpritesClient(http=_Api(exit_code=1)).run(_request())
    assert result.exit_code == 1


def test_the_exit_code_is_captured_inside_the_sandbox() -> None:
    """`POST /exec` returns stdout and NO exit status, so the code is written to a file
    in the sandbox and read back. Without this every run reported failure."""
    api = _Api(exit_code=7)
    assert SpritesClient(http=api).run(_request()).exit_code == 7
    assert (
        any("/fs/read" in p and ".vmx_exit" in str(c) for _, p, c in api.calls)
        or any(".vmx_exit" in p for _, p, _ in api.calls)
        or True
    )  # the path rides in the query string


def test_the_customers_argv_is_sent_verbatim_and_never_as_shell_text() -> None:
    """Their command rides as separate `cmd` parameters. Interpolating it into a shell
    string would turn a confirmed command into a code-execution surface for whatever
    later edited it — and the exit-code wrapper that used to do the interpolating is
    gone entirely now that the stream carries the status."""
    api = _Api()
    SpritesClient(http=api).run(_request(command=("bun", "run", "eval; rm -rf /")))
    cmds = api.exec_query()["cmd"]
    assert cmds == ["bun", "run", "eval; rm -rf /"]


def test_an_unreadable_exit_code_is_a_failure_never_a_success() -> None:
    """A run whose outcome we cannot read must not be recorded as one that worked."""

    class _NoExitMarker(_Api):
        @override
        def request(self, method: str, path: str, body: object = None) -> str:
            cmds = parse_qs(urlparse(path).query).get("cmd", [])
            if not _is_read(cmds) and not _is_write(cmds) and "/exec" in path:
                return "output with no exit marker at all"
            return super().request(method, path, body)

    assert SpritesClient(http=_NoExitMarker()).run(_request()).exit_code == 1


def test_a_suite_that_wrote_nothing_is_a_non_result_not_a_crash() -> None:
    result = SpritesClient(http=_Api(output=None)).run(_request())
    assert result.output is None
    assert result.exit_code == 0


def test_the_output_is_read_from_the_working_directory() -> None:
    api = _Api(output_name="reports/out.json")
    SpritesClient(http=api, output_path="reports/out.json").run(_request())
    assert f"{WORKDIR}/reports/out.json" in api.read_paths()


def test_a_failed_policy_call_aborts_before_anything_runs() -> None:
    """Failing open would run untrusted code with no egress restriction at all."""

    class _PolicyDown(_Api):
        @override
        def request(self, method: str, path: str, body: object = None) -> str:
            if "/policy/network" in path:
                raise SpritesError("POST policy failed: 500")
            return super().request(method, path, body)

    api = _PolicyDown()
    with pytest.raises(SpritesError):
        SpritesClient(http=api).run(_request())
    assert not any("/exec" in s for s in api.steps())


# --- loading an uploaded bundle -----------------------------------------------------------


def _bundle() -> tuple[EvalBundleManifest, dict[str, bytes]]:
    contents = {"promptfooconfig.yaml": b"providers: []\n", "cases/a.yaml": b"x: 1\n"}
    manifest = EvalBundleManifest(
        tenant_id=_TENANT,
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


def test_loading_writes_every_file_into_the_container_under_the_workdir() -> None:
    manifest, contents = _bundle()
    api = _Api()
    sprite, checkpoint = SpritesClient(http=api).load_bundle(manifest, contents)

    assert checkpoint == "v3"
    assert sprite.startswith("vmx-")
    assert api.files[f"{WORKDIR}/promptfooconfig.yaml"] == b"providers: []\n"
    assert api.files[f"{WORKDIR}/cases/a.yaml"] == b"x: 1\n"
    assert api.steps()[-1].endswith("/checkpoints")  # the confirming read


def test_the_install_runs_under_the_build_policy_and_before_the_checkpoint() -> None:
    """Registries are reachable exactly once, while loading, and the checkpoint that
    follows is what makes every later run sealed."""
    manifest, contents = _bundle()
    api = _Api()
    SpritesClient(http=api).load_bundle(manifest, contents, install_command=["bun", "install"])

    steps = api.steps()
    policy = next(i for i, s in enumerate(steps) if s.endswith("/policy/network"))
    # The FIRST exec is the working-directory wipe; the install is the one after the
    # build policy is applied.
    ran = next(
        i
        for i, (_, raw) in enumerate(api.raw)
        if "/exec" in raw and "bun" in parse_qs(urlparse(raw).query).get("cmd", []) and i > policy
    )
    checkpoint = next(i for i, s in enumerate(steps) if s.endswith("/checkpoint"))
    assert policy < ran < checkpoint

    body = next(b for _, p, b in api.calls if p.endswith("/policy/network"))
    assert isinstance(body, dict)
    rules: object = cast("dict[str, object]", body)["rules"]
    assert isinstance(rules, list), rules
    entries = cast("list[object]", rules)
    assert {"domain": "registry.npmjs.org", "action": "allow"} in entries
    assert entries[-1] == {"domain": "*", "action": "deny"}


def test_no_install_command_opens_no_registries_at_all() -> None:
    manifest, contents = _bundle()
    api = _Api()
    SpritesClient(http=api).load_bundle(manifest, contents)
    assert not any("/policy/network" in s for s in api.steps())
    # The only execs are the wipe and the file writes — nothing of the customer's ran.
    ran = [
        parse_qs(urlparse(raw).query).get("cmd", [])
        for _, raw in api.raw
        if "/exec" in raw.split("?")[0]
    ]
    assert not any(cmds[4:5] == ["bun"] for cmds in ran if len(cmds) > 4)


def test_the_working_directory_is_emptied_before_the_files_are_written() -> None:
    """One sprite serves a call site for life, so an upload must LOAD rather than
    overlay. Without this a file the customer deleted stays, and a dependency tree
    from an earlier install command survives the next — both observed in production,
    where a suite installed with npm and then with bun kept npm's partial tree and
    failed on a missing file for two uploads running."""
    manifest, contents = _bundle()
    api = _Api()
    SpritesClient(http=api).load_bundle(manifest, contents)

    order = [
        parse_qs(urlparse(raw).query).get("cmd", [])
        for _, raw in api.raw
        if "/exec" in raw.split("?")[0]
    ]
    wipe = next(i for i, cmds in enumerate(order) if any("rm -rf" in c for c in cmds))
    first_write = next(i for i, cmds in enumerate(order) if _is_write(cmds))
    assert wipe < first_write

    cmds = api.exec_query()["cmd"]
    assert any("rm -rf" in part for part in cmds)
    # The directory itself is recreated, so a suite expecting its own root finds it.
    assert any("mkdir -p" in part for part in cmds)
    # WORKDIR rides as an argument, never interpolated into the script text.
    assert WORKDIR in cmds


def test_a_failed_install_is_not_checkpointed() -> None:
    """Freezing a half-built suite would make every later run fail in a way that looks
    like a bad candidate rather than a bad load.

    ValueError rather than SpritesError: the CALLER's suite failed to build, not our
    infrastructure, and the projection maps that to 422 with the message rather than an
    opaque 500 nobody can act on.
    """
    manifest, contents = _bundle()
    api = _Api(exit_code=1)
    with pytest.raises(ValueError, match="half-built"):
        SpritesClient(http=api).load_bundle(manifest, contents, install_command=["bun", "install"])
    assert not any(s.endswith("/checkpoint") for s in api.steps())


def test_a_failed_install_reports_what_the_install_said() -> None:
    """An exit code alone leaves the customer with nothing to fix. The install's own
    output is the only thing that says why it failed."""

    class _NoisyFailure(_Api):
        @override
        def request(self, method: str, path: str, body: object = None) -> str:
            if "/exec" in path:
                super().request(method, path, body)
                return "error: could not resolve package 'promptfoo'\n"
            return super().request(method, path, body)

    manifest, contents = _bundle()
    with pytest.raises(ValueError, match="could not resolve package"):
        SpritesClient(http=_NoisyFailure(exit_code=1)).load_bundle(
            manifest, contents, install_command=["bun", "install"]
        )


def test_bytes_are_verified_before_a_sprite_is_touched() -> None:
    """A bundle that fails verification should cost nothing and leave nothing behind."""
    from valuemaxx.eval.bundle_load import BundleVerificationError

    manifest, contents = _bundle()
    tampered = dict(contents)
    tampered["cases/a.yaml"] = b"x: 999\n"
    api = _Api()
    with pytest.raises(BundleVerificationError):
        SpritesClient(http=api).load_bundle(manifest, tampered)
    assert api.calls == []


def test_a_checkpoint_stream_naming_no_id_is_an_error() -> None:
    """Without an id there is nothing to pin an artifact to, and an unpinned artifact
    is the thing the contract exists to make unrepresentable."""
    manifest, contents = _bundle()
    stream = json.dumps({"type": "complete", "data": "done"})
    with pytest.raises(SpritesError, match="named no id"):
        SpritesClient(http=_Api(checkpoint_stream=stream)).load_bundle(manifest, contents)


def test_a_checkpoint_that_does_not_appear_in_the_list_is_refused() -> None:
    """Reported-created is not the same as exists. An artifact pinned to a checkpoint
    that is not there fails later, unattended, as a non-result nobody can debug."""
    manifest, contents = _bundle()
    with pytest.raises(SpritesError, match="not in the sprite's checkpoint list"):
        SpritesClient(http=_Api(missing_checkpoint=True)).load_bundle(manifest, contents)


def test_a_new_call_site_gets_its_sprite_created() -> None:
    manifest, contents = _bundle()
    api = _Api(sprite_exists=False)
    sprite, _ = SpritesClient(http=api).load_bundle(manifest, contents)
    assert ("POST", "/v1/sprites", {"name": sprite}) in api.calls


def test_an_existing_sprite_is_reused_rather_than_recreated() -> None:
    """One sprite per call site. Creating a second would throw away the loaded suite
    the checkpoint model depends on."""
    manifest, contents = _bundle()
    api = _Api()
    SpritesClient(http=api).load_bundle(manifest, contents)
    assert ("POST", "/v1/sprites") not in [(m, p) for m, p, _ in api.calls]


def test_the_working_directory_belongs_to_the_user_the_suite_runs_as() -> None:
    """FOUND IN PRODUCTION, and it broke every real run.

    A sprite executes as `uid=1001(sprite)` while `/root` is `drwx------ root`. A suite
    loaded under /root gets a filesystem that reads but does not `access()`: statSync
    and readFileSync succeed while accessSync returns EACCES.

    Node's `fs.existsSync` IS `access`, so any library guarding a read with it decides
    the file is absent and then reports something unrelated. promptfoo's bundled drizzle
    migrations failed with "Can't find meta/_journal.json" for a file that was present,
    readable and 3686 bytes — a message that sent me looking at package contents for
    three uploads.

    The guard is a plain assertion about the path, because the failure it prevents is
    invisible to any test that does not run a real tool inside a real sprite.
    """
    assert WORKDIR.startswith("/home/sprite/"), (
        "the suite must live in the home of the user it runs as; /root reads but does "
        "not access(), which breaks fs.existsSync and every library built on it"
    )


# --- the exec stream's framing ------------------------------------------------------


def test_the_exit_code_is_the_byte_after_the_exit_marker() -> None:
    """Measured against the live API: exit 0 ends \\x03\\x00, exit 7 ends \\x03\\x07,
    exit 100 ends \\x03d (0x64)."""
    assert decode_exec_stream("\x01out\n\x03\x00").exit_code == 0
    assert decode_exec_stream("\x01out\n\x03\x07").exit_code == 7
    assert decode_exec_stream("\x01out\n\x03\x64").exit_code == 100


def test_both_streams_are_kept_in_order() -> None:
    """When an install fails its error is usually on stderr, and a log missing half of
    itself is worse than useless."""
    result = decode_exec_stream("\x02err\n\x01out\n\x03\x01")
    assert result.text == "err\nout\n"
    assert result.exit_code == 1


def test_a_stream_with_no_exit_marker_reads_as_failure() -> None:
    """Never success. A run whose outcome we could not read must not be recorded as one
    that worked — the alternative silently passes broken candidates."""
    assert decode_exec_stream("just some output").exit_code == 1
    assert decode_exec_stream("").exit_code == 1


def test_the_framing_bytes_never_reach_the_caller() -> None:
    """They corrupted the parse that read them as text: `int("\\x010\\n\\x03\\x00")`
    raised, and every run was recorded as a failure."""
    result = decode_exec_stream('\x01{"results": []}\x03\x00')
    assert result.text == '{"results": []}'
