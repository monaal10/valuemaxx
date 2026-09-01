"""Running one eval arm in a Fly Sprite.

The impure half of :mod:`valuemaxx.eval.sandbox`. That module decides WHAT may run and
what it may reach; this one talks to the API. HTTP is injected, as everywhere else in
this codebase, so the ordering rules below are testable without a network.

**The order is the security property.** Three things happen before the command, and
each fails silently if moved after it:

1. **Apply the network policy.** Sprites has no default-deny — unrestricted egress is
   its default — so "not yet applied" does not mean "restricted", it means "reaches
   everything". A policy that will not apply aborts the run rather than failing open.
2. **Restore the checkpoint.** Otherwise the suite runs against whatever the last run
   left behind, and a suite that scribbled on its own filesystem quietly measures
   something else.
3. **Only then exec.**

The sprite is left hibernating rather than deleted. One sprite holds one call site's
loaded suite; deleting it would throw that away and make the next run reload it, which
needs egress to wherever the suite lives — exactly what the egress tier forbids.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast
from urllib.parse import quote, unquote, urlencode

from valuemaxx.core import AtmError
from valuemaxx.eval.bundle_load import sprite_name_for, verify_bundle_contents
from valuemaxx.eval.runner import LaunchResult
from valuemaxx.eval.sandbox import build_network_policy

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from valuemaxx.core.eval import EvalBundleManifest
    from valuemaxx.eval.sandbox import SandboxLaunchRequest


class SpritesError(AtmError):
    """A Sprites call failed, so the run must not proceed."""


class SpritesHttp(Protocol):
    """One request against the Sprites API, returning the raw body."""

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

        # 1. Policy first. Sprites' default is unrestricted, so this is what makes the
        #    sandbox a sandbox.
        self.http.request("POST", f"/v1/sprites/{sprite}/policy/network", request.network_policy)
        # 2. Then a known filesystem state.
        self.http.request(
            "POST",
            f"/v1/sprites/{sprite}/checkpoints/{quote(request.checkpoint, safe='')}/restore",
        )
        # 3. Only now the customer's command.
        query = urlencode(
            [("cmd", part) for part in request.command]
            + [("env", f"{name}={value}") for name, value in sorted(request.env.items())]
        )
        raw = self.http.request("POST", f"/v1/sprites/{sprite}/exec?{query}")
        exit_code, timed_out = _exit_of(raw)

        # A suite that produced nothing is a non-result, not a crash: `output=None`
        # becomes a typed reason upstream rather than an exception here.
        output = self._read_output(sprite)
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
        3. **Write the files**, each at the manifest's own path. Those paths were
           validated as plain relative paths when the manifest was parsed, which is
           what stops a write landing outside the working directory.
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
        self._ensure_sprite(quoted)

        for file in manifest.files:
            self.http.request(
                "PUT",
                f"/v1/sprites/{quoted}/fs/{quote(file.path, safe='/')}",
                {
                    "contents": base64.b64encode(contents[file.path]).decode("ascii"),
                    "encoding": "base64",
                },
            )

        if install_command:
            # The only call with registries reachable, and it happens before the
            # checkpoint so its results are frozen into every later run.
            self.http.request(
                "POST", f"/v1/sprites/{quoted}/policy/network", build_network_policy()
            )
            query = urlencode([("cmd", part) for part in install_command])
            raw = self.http.request("POST", f"/v1/sprites/{quoted}/exec?{query}")
            exit_code, _ = _exit_of(raw)
            if exit_code != 0:
                raise SpritesError(
                    f"installing dependencies failed with exit {exit_code}; refusing to "
                    "checkpoint a half-built suite"
                )

        raw = self.http.request("POST", f"/v1/sprites/{quoted}/checkpoints")
        checkpoint = _object(raw).get("version")
        if not isinstance(checkpoint, str) or not checkpoint:
            raise SpritesError(
                "the checkpoint call returned no version; without one there is nothing "
                "to pin an artifact to"
            )
        return sprite, checkpoint

    def _ensure_sprite(self, quoted: str) -> None:
        """Create the sprite if this call site has never been loaded before."""
        try:
            self.http.request("GET", f"/v1/sprites/{quoted}")
        except SpritesError:
            self.http.request("POST", "/v1/sprites", {"name": unquote(quoted)})

    def _read_output(self, sprite: str) -> str | None:
        try:
            raw = self.http.request(
                "GET", f"/v1/sprites/{sprite}/fs/{quote(self.output_path, safe='')}"
            )
        except SpritesError:
            return None
        payload = _object(raw)
        contents = payload.get("contents")
        return contents if isinstance(contents, str) else None


def _exit_of(raw: str) -> tuple[int, bool]:
    """Read the exit code, treating an unreadable answer as a failure not a success."""
    payload = _object(raw)
    code = payload.get("exit_code")
    if isinstance(code, bool) or not isinstance(code, int):
        # Never default to 0. A run whose outcome we cannot read must not be recorded
        # as one that succeeded.
        return 1, False
    # Sprites reports a timeout as a terminated command; 124 is the conventional code.
    return code, code == 124


def _object(raw: str) -> dict[str, object]:
    try:
        payload: object = json.loads(raw) if raw.strip() else None
    except json.JSONDecodeError:
        return {}
    return cast("dict[str, object]", payload) if isinstance(payload, dict) else {}


@dataclass(frozen=True, slots=True)
class UrllibSpritesHttp:
    """The production transport. Nothing here decides anything; it only moves bytes."""

    token: str
    base_url: str = "https://api.sprites.dev"
    timeout: float = 60.0

    def request(self, method: str, path: str, body: object = None) -> str:
        """Perform one API call, raising :class:`SpritesError` on any failure.

        Every failure raises rather than returning something falsy: a caller that
        treated an error as an empty answer would run the customer's command with no
        policy applied.
        """
        import urllib.error
        import urllib.request

        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers={
                "authorization": f"Bearer {self.token}",
                "content-type": "application/json",
                "accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raise SpritesError(f"{method} {path} failed: {exc.code}") from exc
        except OSError as exc:
            raise SpritesError(f"{method} {path} failed: {exc}") from exc


__all__ = ["SpritesClient", "SpritesError", "SpritesHttp", "UrllibSpritesHttp"]
