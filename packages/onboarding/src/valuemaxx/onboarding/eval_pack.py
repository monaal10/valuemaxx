"""Packing a customer's eval suite into an uploadable bundle.

This runs on the customer's machine and decides what leaves it. That makes its most
important behaviour the refusals, not the packing: everything it sends, we then hold.

Three rules do that work, and they are deliberately layered rather than trusted
individually, because each one alone has a gap the next covers:

* **Directory pruning** keeps a dependency tree or a ``.git`` history from riding along
  with a suite that is genuinely a handful of files.
* **Filenames** exclude credential-shaped files whatever is inside them. A key file
  whose bytes happen not to trip the content scanner is still a key file, and its name
  is the more reliable signal.
* **Content scanning** catches the key pasted into the middle of a helper module, where
  no filename rule would ever look.

A secret is a **refusal, not a redaction**. Redacting would hand back a suite that
differs from the one the customer wrote, and every result it later produced would
describe code they never saw. Better to stop and name the file.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from valuemaxx.domain.eval import (
    MAX_BUNDLE_BYTES,
    MAX_BUNDLE_FILE_BYTES,
    MAX_BUNDLE_FILES,
    EvalBundleFile,
)
from valuemaxx.onboarding.redact import contains_secret
from valuemaxx.onboarding.rules import IGNORED_DIRS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

# Filenames that are credentials by convention. Matched on the whole name or the
# suffix, before anything is read.
_CREDENTIAL_SUFFIXES: Final[tuple[str, ...]] = (".pem", ".key", ".p12", ".pfx", ".keystore")
_CREDENTIAL_NAMES: Final[frozenset[str]] = frozenset(
    {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials", "credentials.json"}
)
_CREDENTIAL_STEMS: Final[tuple[str, ...]] = (".env", "secrets", "secret")

# Build output. Never an input to a suite, and packing it is how a 7-file suite turns
# into a repository. Pruned in addition to `IGNORED_DIRS`, which is tuned for the
# outcome scanner rather than for this.
_BUILD_DIRS: Final[frozenset[str]] = frozenset({"artifacts", "out", "output", "logs", "tmp"})

# Build logs in particular are worth calling out. They are pure output, and they are
# full of content-hashed asset filenames — long, mixed-case, high-entropy tokens that
# look exactly like credentials to any entropy heuristic. Packing one meant a real
# repository was refused because `space-grotesk-<hash>.woff2` tripped the scanner.
_BUILD_SUFFIXES: Final[tuple[str, ...]] = (".log", ".tsbuildinfo", ".map")

# Lockfiles are PACKED but never content-scanned, and the distinction matters.
#
# A lockfile belongs in a suite: it is what makes the install reproducible, so dropping
# it would change what runs. But it is also wall-to-wall integrity digests — long,
# mixed-case, high-entropy base64 — which is indistinguishable from a credential to any
# entropy heuristic. Scanning one produces false positives and nothing else, and a
# false positive here blocks the whole upload. A real repository was refused over
# `bun.lock` before this existed.
#
# The trade is stated rather than hidden: a secret pasted INTO a lockfile would not be
# caught. Lockfiles are generated rather than hand-edited, which makes that unlikely,
# and the alternative is a packer that refuses every real project.
_UNSCANNED_NAMES: Final[frozenset[str]] = frozenset(
    {
        "bun.lock",
        "bun.lockb",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "uv.lock",
        "cargo.lock",
        "gemfile.lock",
        "composer.lock",
    }
)


class BundlePackError(Exception):
    """A suite could not be packed. Always names the file that caused it."""


@dataclass(frozen=True, slots=True)
class PackedBundle:
    """The described files and the bytes they describe, ready to upload."""

    manifest_files: tuple[EvalBundleFile, ...]
    contents: Mapping[str, bytes]


def _is_credential_filename(name: str) -> bool:
    """True iff ``name`` is credential-shaped, regardless of its contents."""
    lowered = name.casefold()
    if lowered in _CREDENTIAL_NAMES or lowered.endswith(_CREDENTIAL_SUFFIXES):
        return True
    # `.env`, `.env.local`, `secrets.dev.json`, `secret.yaml` — the credential part is
    # the leading segment, and anything after it is an environment or a format.
    head = lowered.split(".")[0] if not lowered.startswith(".") else "." + lowered.split(".")[1]
    return head in _CREDENTIAL_STEMS


def _walk(root: Path) -> list[Path]:
    """Every packable file under ``root``, pruning ignored directories as it descends.

    Pruning during the walk rather than filtering afterwards is load-bearing for speed:
    a repository's ``node_modules`` holds more files than everything else combined, and
    walking it to throw it away took seconds on a real customer repo.
    """
    found: list[Path] = []
    stack = [root]
    while stack:
        current = stack.pop()
        for entry in sorted(current.iterdir()):
            if entry.is_symlink():
                raise BundlePackError(
                    f"{entry.relative_to(root).as_posix()} is a symlink; following it "
                    "could pull in a file from outside the suite directory"
                )
            if entry.is_dir():
                if (
                    entry.name in IGNORED_DIRS
                    or entry.name in _BUILD_DIRS
                    or entry.name.startswith(".")
                ):
                    continue
                stack.append(entry)
            elif entry.is_file():
                found.append(entry)
    return found


def pack_suite(root: Path) -> PackedBundle:
    """Pack the suite at ``root`` into an uploadable bundle.

    Raises:
        BundlePackError: the directory is missing or empty, a file is a symlink, a file
            exceeds a cap, or a file contains something secret-shaped.
    """
    if not root.is_dir():
        raise BundlePackError(f"{root} does not exist or is not a directory")

    files: list[EvalBundleFile] = []
    contents: dict[str, bytes] = {}
    total = 0

    for path in sorted(_walk(root)):
        relative = path.relative_to(root).as_posix()
        if _is_credential_filename(path.name) or path.name.casefold().endswith(_BUILD_SUFFIXES):
            continue

        raw = path.read_bytes()
        if len(raw) > MAX_BUNDLE_FILE_BYTES:
            raise BundlePackError(
                f"{relative} is {len(raw)} bytes, over the {MAX_BUNDLE_FILE_BYTES}-byte "
                "per-file cap; a large fixture belongs in the suite's own storage"
            )

        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            # Undecodable bytes cannot be scanned. A binary fixture is a legitimate part
            # of a suite, so it is packed and the filename rules are what guard it.
            text = None
        unscanned = path.name.casefold() in _UNSCANNED_NAMES
        if text is not None and not unscanned and contains_secret(text):
            raise BundlePackError(
                f"{relative} contains something secret-shaped, so nothing was uploaded. "
                "Move it to an environment variable and pack again — the packer will "
                "not redact it, because a suite we quietly edited is not the suite you "
                "wrote. This check is a heuristic and can be wrong: a long random-looking "
                "string such as a content-hashed filename can trip it. If that is what "
                "this is, point the command at the suite directory itself rather than a "
                "directory holding build output"
            )

        total += len(raw)
        if total > MAX_BUNDLE_BYTES:
            raise BundlePackError(
                f"the suite exceeds the {MAX_BUNDLE_BYTES}-byte total cap at {relative}"
            )
        if len(files) + 1 > MAX_BUNDLE_FILES:
            raise BundlePackError(
                f"the suite has more than {MAX_BUNDLE_FILES} files; an eval suite is "
                "config and cases, and anything larger is a repository"
            )

        files.append(
            EvalBundleFile(
                path=relative, size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()
            )
        )
        contents[relative] = raw

    if not files:
        raise BundlePackError(f"{root} has no files to pack")
    return PackedBundle(manifest_files=tuple(files), contents=contents)


__all__ = ["BundlePackError", "PackedBundle", "pack_suite"]
