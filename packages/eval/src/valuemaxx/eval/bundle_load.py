"""Turning an uploaded bundle into something a sandbox can run.

The pure half of loading. It decides which sprite a bundle belongs in and whether the
bytes that arrived are the bytes the manifest described; the server does the writing.

Verification is not ceremony. The manifest and the bytes travel in the same request
from the same untrusted client, so a matching digest does not prove the customer's
intent — what it proves is that the thing we loaded is the thing the manifest describes,
which is what makes every later statement about "the suite" refer to something
definite. Without it, an artifact records a suite whose contents nobody ever checked.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Protocol

from valuemaxx.core import AtmError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from valuemaxx.core.ids import TenantId
    from valuemaxx.domain.eval import EvalBundleManifest

# Long enough that two call sites will not collide, short enough to stay inside the
# 63-character label limit with the prefix.
_DIGEST_CHARS = 32


class BundleLoader(Protocol):
    """Loads a verified bundle into a sandbox and freezes it.

    Injected, like every other impure seam here: the implementation talks to Sprites and
    lives in the server app, so the eval package never imports a surface. Returns the
    ``(sprite, checkpoint)`` pair that identifies what was loaded.
    """

    def load_bundle(
        self,
        manifest: EvalBundleManifest,
        contents: Mapping[str, bytes],
        *,
        install_command: Sequence[str] | None = None,
    ) -> tuple[str, str]: ...


class BundleVerificationError(AtmError):
    """The uploaded bytes are not what the manifest described, so nothing is loaded."""


def sprite_name_for(tenant_id: TenantId, call_site_id: str) -> str:
    """The sprite that holds this call site's suite.

    Derived rather than stored, so the same call site always resolves to the same
    sandbox and two tenants can never land in one. It is a digest rather than a
    readable name on purpose: sprite names are org-scoped and show up in our own
    tooling, and a customer's internal call-site identifier does not belong scattered
    through it. It also sidesteps every question about what characters a customer's
    identifier might contain.
    """
    digest = hashlib.sha256(f"{tenant_id}\x00{call_site_id}".encode()).hexdigest()
    return f"vmx-{digest[:_DIGEST_CHARS]}"


def verify_bundle_contents(manifest: EvalBundleManifest, contents: Mapping[str, bytes]) -> None:
    """Check the uploaded bytes against the manifest, exactly.

    The match is in both directions. A described file that did not arrive would load a
    suite missing a piece; an arrived file that was not described is one nobody checked
    a digest for, and writing it into the sandbox because it shared a request would
    make the manifest a suggestion rather than the contract.

    Raises:
        BundleVerificationError: anything disagrees.
    """
    described = {file.path for file in manifest.files}
    arrived = set(contents)

    if missing := sorted(described - arrived):
        raise BundleVerificationError(
            f"the manifest describes {len(missing)} file(s) that did not arrive: "
            f"{', '.join(missing[:5])}"
        )
    if undeclared := sorted(arrived - described):
        raise BundleVerificationError(
            f"{len(undeclared)} undeclared file(s) arrived and would be written "
            f"unchecked: {', '.join(undeclared[:5])}"
        )

    for file in manifest.files:
        raw = contents[file.path]
        if len(raw) != file.size_bytes:
            raise BundleVerificationError(
                f"{file.path} is {len(raw)} bytes but the manifest declared "
                f"{file.size_bytes}: size disagrees with the bytes"
            )
        if hashlib.sha256(raw).hexdigest() != file.sha256:
            raise BundleVerificationError(
                f"{file.path} does not match its declared digest; the bytes that "
                "arrived are not the bytes that were packed"
            )


__all__ = ["BundleLoader", "BundleVerificationError", "sprite_name_for", "verify_bundle_contents"]
