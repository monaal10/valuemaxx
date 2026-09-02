"""Packing a suite directory into an uploadable bundle.

The packer runs on the customer's machine and decides what leaves it. Its most
important behaviour is what it refuses to send.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

import pytest
from valuemaxx.domain.eval import MAX_BUNDLE_FILE_BYTES, MAX_BUNDLE_FILES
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


def test_build_output_is_not_packed(tmp_path: Path) -> None:
    """Build output is never an input to a suite, and packing it is how a seven-file
    suite turns into a repository."""
    root = _suite(
        tmp_path,
        {
            "promptfooconfig.yaml": "x: 1\n",
            "artifacts/test/build.log": "built dist/assets/x.woff2\n",
            "out/bundle.js": "console.log(1)\n",
            "app.tsbuildinfo": "{}",
        },
    )
    assert [f.path for f in pack_suite(root).manifest_files] == ["promptfooconfig.yaml"]


def test_a_build_log_full_of_hashed_filenames_does_not_block_the_upload(tmp_path: Path) -> None:
    """A real regression. Content-hashed asset names are long, mixed-case and
    high-entropy, so they look exactly like credentials to the scanner — and a real
    repository was refused because of one. Build logs are pure output, so the fix is
    not to pack them rather than to weaken the scanner."""
    root = _suite(
        tmp_path,
        {
            "promptfooconfig.yaml": "x: 1\n",
            "artifacts/test/build.log": (
                "public-web build: dist/assets/"
                "space-grotesk-B1Vu9kQ2xLmNpQ4rT7wYzA3sD.woff2 4.20 kB\n"
            ),
        },
    )
    assert [f.path for f in pack_suite(root).manifest_files] == ["promptfooconfig.yaml"]


def test_a_lockfile_is_packed_but_not_scanned(tmp_path: Path) -> None:
    """A real regression, and a deliberate trade. A lockfile belongs in the suite —
    it is what makes the install reproducible — but it is wall-to-wall integrity
    digests, which no entropy heuristic can tell from credentials. Dropping it would
    change what runs; scanning it refused a real repository."""
    root = _suite(
        tmp_path,
        {
            "promptfooconfig.yaml": "x: 1\n",
            "bun.lock": '"sha512-B1Vu9kQ2xLmNpQ4rT7wYzA3sDfGhJkLmNpQrStUvWxYz01234567=="\n',
        },
    )
    assert sorted(f.path for f in pack_suite(root).manifest_files) == [
        "bun.lock",
        "promptfooconfig.yaml",
    ]


def test_a_secret_outside_a_lockfile_is_still_caught(tmp_path: Path) -> None:
    """The lockfile exemption is narrow: it is keyed on the filename, so it cannot be
    used to smuggle a key through any other file."""
    root = _suite(
        tmp_path,
        {
            "promptfooconfig.yaml": "x: 1\n",
            "bun.lock": '"sha512-B1Vu9kQ2xLmNpQ4rT7wYzA3sDfGhJkLmNpQrStUvWxYz01234567=="\n',
            "setup.ts": 'const k = "sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"\n',
        },
    )
    with pytest.raises(BundlePackError, match=r"setup\.ts"):
        pack_suite(root)
