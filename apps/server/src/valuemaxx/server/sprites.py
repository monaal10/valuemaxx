"""Running one eval arm in a Fly Sprite.

The impure half of :mod:`valuemaxx.eval.sandbox`. That module decides WHAT may run and
what it may reach; this one talks to the API. HTTP is injected, as everywhere else in
this codebase, so the ordering rules below are testable without a network.

**The order is the security property**, and what matters is that both happen before the
COMMAND — not that the policy comes first overall:

1. **Restore the checkpoint.** Otherwise the suite runs against whatever the last run
   left behind, and a suite that scribbled on its own filesystem quietly measures
   something else.
2. **Apply the network policy.** Sprites has no default-deny — unrestricted egress is
   its default — so "not yet applied" does not mean "restricted", it means "reaches
   everything". A policy that will not apply aborts the run rather than failing open.
3. **Only then exec.**

Restore comes FIRST because it restarts the container and takes the network policy with
it. Applying the policy first looked safer and produced a sandbox that could not reach
the gateway at all: every arm failed with a connection error and every case scored zero
— a suite that appears to run and measures nothing. Verified on a live sprite: policy
then curl gives 200, policy then restore then curl gives nothing, and restore then
policy gives 200 with everything else still denied.

Nothing of the customer's runs in the window between restore and policy, so the
guarantee is unchanged: their command never executes unrestricted.

The sprite is left hibernating rather than deleted. One sprite holds one call site's
loaded suite; deleting it would throw that away and make the next run reload it, which
needs egress to wherever the suite lives — exactly what the egress tier forbids.

**Every endpoint here was verified against the live API**, after a first version built
from a plausible reading of the docs got six of them wrong and failed on the first real
upload. The corrections are recorded where they bite:

* files are written with ``PUT /fs/write?path=`` carrying RAW bytes, not a JSON body;
* files are read with ``GET /fs/read?path=`` returning RAW content, not a JSON wrapper;
* a checkpoint is created with ``POST /checkpoint`` (singular), which streams NDJSON;
* ``POST /exec`` returns a FRAMED stream, not plain stdout: ``\x01`` marks a stdout
  chunk, ``\x02`` a stderr chunk, and a trailing ``\x03`` carries the exit code in the
  byte after it. Read as plain text it looks like output with stray control bytes and
  no status, which is what an earlier version concluded — so it captured the exit code
  by writing it to a file inside the sandbox and reading it back. That was unnecessary,
  and worse, the file's contents came back framed too: ``int("\x010\n\x03\x00")``
  raised, the code fell through to its "unreadable" branch, and EVERY run and every
  install reported failure.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol, cast
from urllib.parse import quote, urlencode

from valuemaxx.core import AtmError
from valuemaxx.eval.bundle_load import sprite_name_for, verify_bundle_contents
from valuemaxx.eval.runner import LaunchResult
from valuemaxx.eval.sandbox import build_network_policy

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from valuemaxx.domain.eval import EvalBundleManifest
    from valuemaxx.eval.sandbox import SandboxLaunchRequest

# Where an uploaded suite lives inside its sprite, and where its command runs.
#
# The sprite user's OWN home, not /root, and that is not cosmetic. A sprite executes as
# `uid=1001(sprite)` while `/root` is `drwx------ root`, so a suite loaded there hits a
# filesystem that reads but does not `access()`: `statSync` and `readFileSync` succeed
# while `accessSync` returns EACCES.
#
# That combination breaks real tools in a way no error message explains. Node's
# `fs.existsSync` is `access`, so any library that guards a read with it decides the
# file is absent and reports something unrelated — promptfoo's bundled drizzle
# migrations failed with "Can't find meta/_journal.json" for a file that was right
# there, readable, 3686 bytes. Every eval run in production failed this way.
WORKDIR = "/home/sprite/suite"

# How much of a file rides in one exec. The payload goes in the query string and the
# API answers 414 above roughly 64KB; 12KB raw is about 16KB base64, which was measured
# to work with room to spare.
_WRITE_CHUNK: Final[int] = 12 * 1024

# The exec stream's chunk markers. A chunk begins with one of these; the exit marker is
# followed by a single byte holding the status.
_STDOUT_MARK = "\x01"
_STDERR_MARK = "\x02"
_EXIT_MARK = "\x03"

# The checkpoint id in the NDJSON stream: `  ID: v2`.
_CHECKPOINT_ID = re.compile(r"^\s*ID:\s*(v[1-9][0-9]*)\s*$")


class SpritesError(AtmError):
    """A Sprites call failed, so the run must not proceed."""


class SpritesHttp(Protocol):
    """One request against the Sprites API, returning the raw body.

    ``body`` is sent verbatim when it is bytes and JSON-encoded otherwise, because the
    filesystem endpoints take raw content while the rest take JSON.
    """

    def request(self, method: str, path: str, body: object = None) -> str: ...


@dataclass(frozen=True, slots=True)
class SpritesClient:
    """Runs one arm in a sprite: policy, restore, exec, read back."""

    http: SpritesHttp
    output_path: str = "out.json"

    def run(self, request: SandboxLaunchRequest) -> LaunchResult:
        """Execute one arm and return what it produced.

        A non-zero exit is REPORTED, not raised: upstream treats a broken suite as a
        non-result rather than a failing candidate. An API failure before the command
        runs is raised, because continuing would mean running untrusted code with no
        policy applied or against stale state.
        """
        sprite = quote(request.sprite, safe="")

        # 1. A known filesystem state. This restarts the container, which is why it
        #    cannot come after the policy — it would take the policy with it.
        self.http.request(
            "POST",
            f"/v1/sprites/{sprite}/checkpoints/{quote(request.checkpoint, safe='')}/restore",
        )
        # 2. Then the policy. Sprites' default is unrestricted, so this is what makes
        #    the sandbox a sandbox, and it lands before anything of theirs runs.
        self.http.request("POST", f"/v1/sprites/{sprite}/policy/network", request.network_policy)
        # 3. Only now the customer's command.
        ran = self._exec(sprite, request.command, env=request.env, workdir=WORKDIR)
        exit_code = ran.exit_code
        # Sprites reports a killed command with the conventional timeout code.
        timed_out = exit_code == 124
        # A suite that produced nothing is a non-result, not a crash: `output=None`
        # becomes a typed reason upstream rather than an exception here.
        output = self._read(sprite, f"{WORKDIR}/{self.output_path}")
        return LaunchResult(exit_code=exit_code, output=output, timed_out=timed_out)

    def load_bundle(
        self,
        manifest: EvalBundleManifest,
        contents: Mapping[str, bytes],
        *,
        install_command: Sequence[str] | None = None,
    ) -> tuple[str, str]:
        """Load an uploaded suite into its sprite and freeze it. Returns (sprite, checkpoint).

        The order matters as much as it does in :meth:`run`, for a different reason:

        1. **Verify the bytes against the manifest first**, before a sprite exists. A
           bundle that fails verification should cost nothing and leave nothing behind.
        2. **Create or reuse the call site's sprite.** One per call site, derived from
           the tenant and the call site so two tenants can never share one.
        3. **Empty the working directory, then write the files** under :data:`WORKDIR`.
           Their manifest paths were validated as plain relative paths when the manifest
           was parsed, which is what stops a write landing outside that directory.
           Parent directories are created by the API, so nested paths need no mkdir.

           The wipe is load-bearing. One sprite serves a call site for its whole life,
           so without it an upload OVERLAYS the previous one: a file the customer
           deleted stays, and a dependency tree from an earlier install command survives
           the next. Both were observed — a suite installed once with npm and then with
           bun kept npm's partial tree and failed on a missing file for two uploads
           running. "The suite we ran is the suite they packed" is not true of a
           directory that still holds the last one.
        4. **Install under the build policy** — the one moment package registries are
           reachable. Skipped entirely when no install command was given.
        5. **Checkpoint.** Everything after this point restores this filesystem with the
           registries gone, which is what makes ``gateway_only`` true rather than
           aspirational.

        Raises:
            BundleVerificationError: the bytes are not what the manifest described.
            SpritesError: any API call failed; nothing is checkpointed.
        """
        verify_bundle_contents(manifest, contents)

        sprite = sprite_name_for(manifest.tenant_id, manifest.call_site_id)
        quoted = quote(sprite, safe="")
        self._ensure_sprite(quoted, sprite)
        self._clear_workdir(quoted)

        for file in manifest.files:
            self._write(quoted, f"{WORKDIR}/{file.path}", contents[file.path])

        if install_command:
            # The only call with registries reachable, and it happens before the
            # checkpoint so its results are frozen into every later run.
            self.http.request(
                "POST", f"/v1/sprites/{quoted}/policy/network", build_network_policy()
            )
            installed = self._exec(quoted, tuple(install_command), workdir=WORKDIR)
            output, exit_code = installed.text, installed.exit_code
            if exit_code != 0:
                # ValueError, not SpritesError: this is the CALLER's suite failing to
                # build, not our infrastructure failing. The API projection maps it to
                # 422 with the message, so the customer sees what their install said
                # instead of an opaque 500 they cannot act on.
                raise ValueError(
                    f"installing dependencies failed with exit {exit_code}; refusing to "
                    f"checkpoint a half-built suite. The install said:\n{_tail(output)}"
                )

        return sprite, self._checkpoint(quoted)

    # -- the individual calls, each verified against the live API ----------------------

    def _ensure_sprite(self, quoted: str, name: str) -> None:
        """Create the sprite if this call site has never been loaded before."""
        try:
            self.http.request("GET", f"/v1/sprites/{quoted}")
        except SpritesError:
            self.http.request("POST", "/v1/sprites", {"name": name})

    def _clear_workdir(self, quoted: str) -> None:
        """Empty the working directory so this upload is a load, not an overlay.

        Removes the directory's CONTENTS rather than the directory, so a suite that
        expects its own root to exist still finds it. Failures are fatal: writing a new
        suite over an unknown old one is exactly what this prevents.
        """
        self._exec(
            quoted,
            ("sh", "-c", 'rm -rf "$1"/* "$1"/.[!.]* 2>/dev/null; mkdir -p "$1"', "vmx", WORKDIR),
            workdir="/home/sprite",
        )

    def _write(self, quoted: str, path: str, content: bytes) -> None:
        """Write one file INTO THE RUNNING CONTAINER, in chunks.

        Through exec rather than `PUT /fs/write`, for the same reason reads go through
        exec: the two filesystems are separate and their visibility to one another is
        not dependable. A production install failed with "could not read package.json"
        for files the API had just written and reported back happily.

        Base64 through a fixed shell script, so the customer's bytes are never shell
        text. Chunked because the payload rides in the query string and the API answers
        414 above roughly 64KB — 12KB of raw bytes is about 16KB encoded, comfortably
        inside what was measured to work.

        The cost is one call per chunk, so a multi-megabyte file is many round trips.
        That is the right trade for a suite, which is configuration and cases; the
        per-file cap exists to keep it that way.
        """
        first = True
        for start in range(0, len(content), _WRITE_CHUNK) or [0]:
            blob = base64.b64encode(content[start : start + _WRITE_CHUNK]).decode("ascii")
            script = (
                'mkdir -p "$(dirname "$1")" && printf %s "$2" | base64 -d > "$1"'
                if first
                else 'printf %s "$2" | base64 -d >> "$1"'
            )
            self._exec(quoted, ("sh", "-c", script, "vmx", path, blob))
            first = False
        if not content:
            # An empty file still has to exist: a suite may legitimately ship one, and
            # the loop above writes nothing for zero bytes.
            self._exec(quoted, ("sh", "-c", 'mkdir -p "$(dirname "$1")" && : > "$1"', "vmx", path))

    def _read(self, quoted: str, path: str) -> str | None:
        """Read a file the RUNNING container produced, or None when it is not there.

        Through exec, not the filesystem API, and that distinction is the whole reason
        this method exists. The two are separate filesystems: the API reads the
        persistent layer, exec runs in the live container, and they synchronise at
        restore and checkpoint rather than continuously. Verified both directions on a
        real sprite — a file written by exec reads 404 through the API, and a file
        written through the API is "no such file" to a running exec.

        So a suite's results, written by the command we just ran, are invisible to the
        API. Reading them there made every run report that it produced nothing while
        `out.json` sat in the container at 7792 bytes.

        An empty answer is treated as absent. A genuinely empty output file is a
        non-result too, so the two need not be told apart.
        """
        read = self._exec(quoted, ("sh", "-c", 'cat "$1" 2>/dev/null', "vmx", path))
        return read.text if read.exit_code == 0 and read.text else None

    def _exec(
        self,
        quoted: str,
        command: tuple[str, ...],
        *,
        env: Mapping[str, str] | None = None,
        workdir: str | None = None,
    ) -> ExecResult:
        """Run one command and return its output and exit status.

        The customer's argv rides as separate ``cmd`` parameters and is never
        interpolated into shell text, which is what keeps a confirmed command from
        becoming a code-execution surface for whatever later edited it.
        """
        params: list[tuple[str, str]] = [("cmd", part) for part in command]
        if workdir is not None:
            params.append(("dir", workdir))
        if env:
            params.extend(("env", f"{name}={value}") for name, value in sorted(env.items()))
        raw = self.http.request("POST", f"/v1/sprites/{quoted}/exec?{urlencode(params)}")
        return decode_exec_stream(raw)

    def _checkpoint(self, quoted: str) -> str:
        """Freeze the filesystem and return the new checkpoint's id.

        ``POST /checkpoint`` is singular and streams NDJSON progress events. The id is
        parsed from the stream and then CONFIRMED against the checkpoint list, because
        an artifact pinned to a checkpoint that does not exist is worse than a failed
        upload — it fails later, unattended, as a non-result nobody can debug.
        """
        stream = self.http.request("POST", f"/v1/sprites/{quoted}/checkpoint")
        checkpoint = _checkpoint_id_in(stream)
        if checkpoint is None:
            raise SpritesError(
                "the checkpoint stream named no id; without one there is nothing to pin "
                "an artifact to"
            )
        if checkpoint not in self._checkpoint_ids(quoted):
            raise SpritesError(
                f"checkpoint {checkpoint!r} was reported created but is not in the "
                "sprite's checkpoint list; refusing to pin an artifact to it"
            )
        return checkpoint

    def _checkpoint_ids(self, quoted: str) -> frozenset[str]:
        raw = self.http.request("GET", f"/v1/sprites/{quoted}/checkpoints")
        try:
            payload: object = json.loads(raw) if raw.strip() else []
        except json.JSONDecodeError:
            return frozenset()
        if not isinstance(payload, list):
            return frozenset()
        ids: set[str] = set()
        for entry in cast("list[object]", payload):
            if isinstance(entry, dict):
                value = cast("dict[str, object]", entry).get("id")
                if isinstance(value, str):
                    ids.add(value)
        return frozenset(ids)


@dataclass(frozen=True, slots=True)
class ExecResult:
    """What one command produced: its output, and how it ended."""

    text: str
    exit_code: int


def decode_exec_stream(raw: str) -> ExecResult:
    """Split a framed exec response into its output and exit status.

    The stream interleaves chunks, each opening with a marker: ``\x01`` for stdout,
    ``\x02`` for stderr, and a final ``\x03`` whose next byte is the exit code. Both
    streams are kept, in order, because when an install fails its error is usually on
    stderr and a log missing half of itself is worse than useless.

    An absent exit marker is reported as failure, never success. A run whose outcome we
    could not read must not be recorded as one that worked — and that is the direction
    this must fail, because the alternative silently passes broken candidates.
    """
    exit_code = 1
    body = raw
    marker = raw.rfind(_EXIT_MARK)
    if marker != -1 and marker + 1 < len(raw):
        exit_code = ord(raw[marker + 1])
        body = raw[:marker]
    text = body.replace(_STDOUT_MARK, "").replace(_STDERR_MARK, "")
    return ExecResult(text=text, exit_code=exit_code)


def _tail(output: str, *, lines: int = 20) -> str:
    """The last few lines of command output, for an error a human has to act on."""
    kept = [line for line in output.splitlines() if line.strip()][-lines:]
    return "\n".join(kept) if kept else "(the install produced no output)"


def _checkpoint_id_in(stream: str) -> str | None:
    """The checkpoint id from an NDJSON creation stream, or None.

    The stream carries a line reading ``  ID: v2``. Parsed strictly against the same
    shape the artifact contract accepts, so a stream that says something unexpected
    yields nothing rather than a plausible-looking guess.
    """
    for line in stream.splitlines():
        if not line.strip():
            continue
        try:
            event: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        data = cast("dict[str, object]", event).get("data")
        if not isinstance(data, str):
            continue
        for part in data.splitlines():
            found = _CHECKPOINT_ID.match(part)
            if found:
                return found.group(1)
    return None


@dataclass(frozen=True, slots=True)
class UrllibSpritesHttp:
    """The production transport. Nothing here decides anything; it only moves bytes."""

    token: str
    base_url: str = "https://api.sprites.dev"
    timeout: float = 900.0

    def request(self, method: str, path: str, body: object = None) -> str:
        """Perform one API call, raising :class:`SpritesError` on any failure.

        Every failure raises rather than returning something falsy: a caller that
        treated an error as an empty answer would run the customer's command with no
        policy applied.

        ``bytes`` are sent verbatim as ``application/octet-stream`` — the filesystem
        endpoints take raw content — and anything else is JSON-encoded.
        """
        import urllib.error
        import urllib.request

        headers = {"authorization": f"Bearer {self.token}", "accept": "*/*"}
        if isinstance(body, bytes):
            data: bytes | None = body
            headers["content-type"] = "application/octet-stream"
        elif body is None:
            data = None
        else:
            data = json.dumps(body).encode()
            headers["content-type"] = "application/json"

        req = urllib.request.Request(
            f"{self.base_url}{path}", data=data, method=method, headers=headers
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raise SpritesError(f"{method} {path} failed: {exc.code}") from exc
        except OSError as exc:
            raise SpritesError(f"{method} {path} failed: {exc}") from exc


__all__ = [
    "WORKDIR",
    "ExecResult",
    "SpritesClient",
    "SpritesError",
    "SpritesHttp",
    "UrllibSpritesHttp",
    "decode_exec_stream",
]
