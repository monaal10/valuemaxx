"""The bundle contract — what a customer uploads for us to load into a sandbox.

This is the step where our posture changes, and it is worth stating plainly rather
than burying: until a bundle is uploaded we hold no customer source at all. A bundle
means we do. What makes that acceptable is scope and consent — it is the suite
directory the customer chose to send, not their repository, and it arrives because
they ran a command rather than because we were granted access to go and read it. The
caps and path rules below are what keep "the suite directory" from quietly becoming
"whatever the packer felt like sending".

Every rule here is enforced on OUR side. The packer runs on the customer's machine, so
its manifest is an untrusted input: a client that is buggy, modified or hostile must
not be able to write outside the suite directory, and must not be able to fill a
sandbox's disk. Validating only at pack time would put the check on the wrong side of
the trust boundary.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Final, Literal

from pydantic import Field, model_validator
from valuemaxx.core.base import StrictModel, TenantScopedModel
from valuemaxx.domain.eval.artifact import EvalEgressTier, validate_egress_and_hosts
from valuemaxx.domain.eval.customer_eval import EvalRunnerSpec
from valuemaxx.domain.eval.paths import ensure_safe_relative_path

# An eval suite is config, cases and a little glue. These caps are generous for that
# and hostile to anything else: a repository, a model checkpoint, a node_modules tree.
# They bound what one upload can cost us before any of it is unpacked.
MAX_BUNDLE_BYTES: Final[int] = 32 * 1024 * 1024
MAX_BUNDLE_FILE_BYTES: Final[int] = 4 * 1024 * 1024
MAX_BUNDLE_FILES: Final[int] = 2_000

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class EvalBundleFile(StrictModel):
    """One file in an uploaded bundle: where it goes, how big, and its digest.

    The digest is the customer's claim about the bytes, checked against the bytes we
    actually received. It is what makes "the suite we loaded is the suite they packed"
    checkable rather than assumed.
    """

    path: str = Field(min_length=1)
    size_bytes: int = Field(ge=0, le=MAX_BUNDLE_FILE_BYTES)
    sha256: str = Field(pattern=_SHA256.pattern)

    @model_validator(mode="after")
    def _path_stays_inside(self) -> EvalBundleFile:
        ensure_safe_relative_path(self.path, what="bundle path")
        return self


class EvalBundleManifest(TenantScopedModel):
    """A described upload, before it becomes an :class:`~.EvalArtifact`.

    The manifest carries everything the artifact will need except the two things only
    we can mint: the sprite it was loaded into and the checkpoint taken afterwards.
    That split is the point — the customer describes the suite, we decide where it
    lives, and the identity of a runnable artifact is ours to issue.
    """

    call_site_id: str = Field(min_length=1)
    files: tuple[EvalBundleFile, ...]
    spec: EvalRunnerSpec
    egress: EvalEgressTier
    allowed_hosts: tuple[str, ...] = ()
    #: Mandatory here for the same reason it is mandatory on the artifact: a suite that
    #: has not declared itself side-effect-free must not be loadable, let alone runnable.
    test_mode: Literal[True] = True
    packed_at: datetime

    @property
    def total_bytes(self) -> int:
        """The unpacked size of the whole bundle."""
        return sum(file.size_bytes for file in self.files)

    @model_validator(mode="after")
    def _bundle_is_within_caps(self) -> EvalBundleManifest:
        if not self.files:
            raise ValueError("a bundle needs at least one file; an empty suite runs nothing")
        if len(self.files) > MAX_BUNDLE_FILES:
            raise ValueError(
                f"{len(self.files)} files exceeds the {MAX_BUNDLE_FILES}-file cap; an eval "
                "suite is config and cases, and anything larger is a repository"
            )
        if self.total_bytes > MAX_BUNDLE_BYTES:
            raise ValueError(
                f"bundle total of {self.total_bytes} bytes exceeds the {MAX_BUNDLE_BYTES}-byte cap"
            )
        return self

    @model_validator(mode="after")
    def _paths_are_distinct(self) -> EvalBundleManifest:
        # Case-insensitively, because macOS and Windows fold case: two paths differing
        # only by case are one file after unpacking, and which one wins is undefined.
        seen: set[str] = set()
        for file in self.files:
            folded = file.path.casefold()
            if folded in seen:
                raise ValueError(
                    f"duplicate bundle path {file.path!r}; which of the two survives "
                    "unpacking is undefined"
                )
            seen.add(folded)
        return self

    @model_validator(mode="after")
    def _egress_and_hosts_agree(self) -> EvalBundleManifest:
        validate_egress_and_hosts(self.egress, self.allowed_hosts)
        return self


__all__ = [
    "MAX_BUNDLE_BYTES",
    "MAX_BUNDLE_FILES",
    "MAX_BUNDLE_FILE_BYTES",
    "EvalBundleFile",
    "EvalBundleManifest",
]
