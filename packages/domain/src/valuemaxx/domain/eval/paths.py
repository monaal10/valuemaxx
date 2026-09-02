"""One rule for every path that crosses into a sandbox, in either direction.

Paths reach us from two untrusted places: the manifest of an uploaded bundle, and the
``output_path`` a customer declared for their suite. Both are written by software
running on the customer's machine, so neither is a promise about anything. A packer
that is buggy, modified or hostile must not be able to name a location outside the
suite directory — writing out of it at load time, or reading out of it when we fetch
the result file afterwards.

The check is deliberately syntactic and total: it never resolves against a real
filesystem, so it cannot be raced, and it does not care whether the target exists.
Anything that is not a plain, relative, forward-slashed path is refused rather than
normalised. Normalising is how traversal bugs happen — ``a/../../b`` has an innocent
normal form and a malicious meaning, and the safe move is to reject the input rather
than to try to be clever about what it "really" means.
"""

from __future__ import annotations

# Components that are never a real file and always a way to move around the tree.
_FORBIDDEN_COMPONENTS = frozenset({"", ".", ".."})


def is_safe_relative_path(path: str) -> bool:
    """True iff ``path`` is a plain relative path that cannot escape its root."""
    if not path or path.startswith("/") or path.startswith("~"):
        return False
    # A backslash is a separator on Windows, so it can carry traversal that a
    # forward-slash-only split would never see.
    if "\\" in path:
        return False
    # A drive letter or scheme makes the path absolute on some platform.
    if ":" in path:
        return False
    # NUL truncates the path in any C filesystem call; other control characters have
    # no business in a filename and are a sign of a crafted manifest.
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    return all(component not in _FORBIDDEN_COMPONENTS for component in path.split("/"))


def ensure_safe_relative_path(path: str, *, what: str) -> str:
    """Return ``path`` unchanged, or raise ``ValueError`` naming ``what`` was unsafe."""
    if not is_safe_relative_path(path):
        raise ValueError(
            f"{what} {path!r} is not a plain relative path; an absolute path, a '..' "
            "component or a backslash can name a location outside the sandbox"
        )
    return path


__all__ = ["ensure_safe_relative_path", "is_safe_relative_path"]
