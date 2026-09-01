"""Packing a suite directory into an uploadable bundle.

The packer runs on the customer's machine and decides what leaves it. Its most
important behaviour is what it refuses to send.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

import pytest
from valuemaxx.core.eval import MAX_BUNDLE_FILE_BYTES, MAX_BUNDLE_FILES
from valuemaxx.onboarding.eval_pack import BundlePackError, pack_suite


def _suite(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    root = tmp_path / "suite"
    for rel, body in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(body, bytes):
            target.write_bytes(body)
        else:
            target.write_text(body)
    return root


def test_it_packs_the_files_with_their_digests(tmp_path: Path) -> None:
    root = _suite(tmp_path, {"promptfooconfig.yaml": "providers: []\n", "cases/a.yaml": "x: 1\n"})
    bundle = pack_suite(root)

    assert sorted(f.path for f in bundle.manifest_files) == ["cases/a.yaml", "promptfooconfig.yaml"]
    assert set(bundle.contents) == {"cases/a.yaml", "promptfooconfig.yaml"}
    # POSIX separators regardless of the platform that packed it.
    assert all("\\" not in f.path for f in bundle.manifest_files)
    by_path = {f.path: f for f in bundle.manifest_files}
    assert by_path["promptfooconfig.yaml"].size_bytes == len(b"providers: []\n")
    assert (
        by_path["promptfooconfig.yaml"].sha256
        == __import__("hashlib").sha256(b"providers: []\n").hexdigest()
    )


def test_it_prunes_dependency_and_vcs_directories(tmp_path: Path) -> None:
    root = _suite(
        tmp_path,
        {
            "promptfooconfig.yaml": "x: 1\n",
            "node_modules/lodash/index.js": "module.exports = 1\n",
            ".git/config": "[core]\n",
            "__pycache__/x.pyc": "junk",
        },
    )
    assert [f.path for f in pack_suite(root).manifest_files] == ["promptfooconfig.yaml"]


# --- what must never leave the customer's machine -----------------------------------


def test_a_file_containing_a_secret_is_refused_not_redacted(tmp_path: Path) -> None:
    """Refused, because redacting would silently change the suite that then runs.

    A packer that quietly rewrote a customer's eval code would produce a run whose
    result describes something they never wrote.
    """
    root = _suite(
        tmp_path,
        {
            "promptfooconfig.yaml": "x: 1\n",
            "helper.ts": 'const key = "sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"\n',
        },
    )
    with pytest.raises(BundlePackError, match=r"helper\.ts"):
        pack_suite(root)


@pytest.mark.parametrize(
    "name",
    [".env", ".env.local", "secrets.dev.json", "private.pem", "id_rsa", "service-account.key"],
)
def test_a_credential_shaped_filename_is_never_packed(tmp_path: Path, name: str) -> None:
    """Excluded by name, whatever is inside. The content scanner is a second net, not
    the first: a key file whose bytes happen not to look secret-shaped is still a key
    file, and its name is the more reliable signal."""
    root = _suite(tmp_path, {"promptfooconfig.yaml": "x: 1\n", name: "nothing suspicious here\n"})
    assert [f.path for f in pack_suite(root).manifest_files] == ["promptfooconfig.yaml"]


def test_a_symlink_is_refused(tmp_path: Path) -> None:
    """Following one would pull in a file from outside the suite directory, which is
    exactly the scope promise the upload rests on."""
    root = _suite(tmp_path, {"promptfooconfig.yaml": "x: 1\n"})
    outside = tmp_path / "outside.txt"
    outside.write_text("secret-ish\n")
    (root / "link.txt").symlink_to(outside)

    with pytest.raises(BundlePackError, match="symlink"):
        pack_suite(root)


# --- caps -----------------------------------------------------------------------------


def test_an_oversized_file_is_refused(tmp_path: Path) -> None:
    root = _suite(
        tmp_path,
        {"promptfooconfig.yaml": "x: 1\n", "big.bin": b"\0" * (MAX_BUNDLE_FILE_BYTES + 1)},
    )
    with pytest.raises(BundlePackError, match=r"big\.bin"):
        pack_suite(root)


def test_too_many_files_is_refused(tmp_path: Path) -> None:
    root = _suite(tmp_path, {f"c{i}.yaml": "x: 1\n" for i in range(MAX_BUNDLE_FILES + 1)})
    with pytest.raises(BundlePackError, match="files"):
        pack_suite(root)


def test_an_empty_suite_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "suite"
    root.mkdir()
    with pytest.raises(BundlePackError, match="no files"):
        pack_suite(root)


def test_a_missing_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(BundlePackError, match="does not exist"):
        pack_suite(tmp_path / "nope")


def test_a_binary_fixture_is_packed_without_being_scanned(tmp_path: Path) -> None:
    """Undecodable bytes cannot be scanned for secrets, and a fixture is a legitimate
    part of a suite. It is packed; the filename rules above are what guard it."""
    root = _suite(
        tmp_path, {"promptfooconfig.yaml": "x: 1\n", "fixtures/audio.bin": b"\xff\xfe\x00"}
    )
    assert sorted(f.path for f in pack_suite(root).manifest_files) == [
        "fixtures/audio.bin",
        "promptfooconfig.yaml",
    ]
