"""Turning an uploaded bundle into something a sandbox can run."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalBaseUrlEnv,
    EvalBundleFile,
    EvalBundleManifest,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
)
from valuemaxx.eval.bundle_load import (
    BundleVerificationError,
    sprite_name_for,
    verify_bundle_contents,
)

_TENANT = TenantId(UUID("11111111-1111-1111-1111-111111111111"))
_NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)


def _manifest(contents: dict[str, bytes]) -> EvalBundleManifest:
    return EvalBundleManifest(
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
        packed_at=_NOW,
    )


# --- the bytes must be the bytes that were described ---------------------------------


def test_matching_contents_verify() -> None:
    contents = {"a.yaml": b"x: 1\n", "b.yaml": b"y: 2\n"}
    verify_bundle_contents(_manifest(contents), contents)


def test_altered_bytes_are_refused() -> None:
    """The digest is what makes "the suite we ran is the suite they packed" a fact."""
    contents = {"a.yaml": b"x: 1\n"}
    manifest = _manifest(contents)
    with pytest.raises(BundleVerificationError, match="digest"):
        verify_bundle_contents(manifest, {"a.yaml": b"x: 2\n"})


def test_a_file_described_but_not_uploaded_is_refused() -> None:
    manifest = _manifest({"a.yaml": b"x: 1\n", "b.yaml": b"y: 2\n"})
    with pytest.raises(BundleVerificationError, match=r"b\.yaml"):
        verify_bundle_contents(manifest, {"a.yaml": b"x: 1\n"})


def test_a_file_uploaded_but_not_described_is_refused() -> None:
    """An undescribed file is one nobody checked the digest of; it must not be written
    into the sandbox just because it arrived in the same request."""
    manifest = _manifest({"a.yaml": b"x: 1\n"})
    with pytest.raises(BundleVerificationError, match=r"undeclared|c\.yaml"):
        verify_bundle_contents(manifest, {"a.yaml": b"x: 1\n", "c.yaml": b"z: 3\n"})


def test_a_size_that_disagrees_with_the_bytes_is_refused() -> None:
    contents = {"a.yaml": b"x: 1\n"}
    base = _manifest(contents)
    manifest = base.model_copy(
        update={
            "files": (
                EvalBundleFile(
                    path="a.yaml", size_bytes=999, sha256=hashlib.sha256(b"x: 1\n").hexdigest()
                ),
            )
        }
    )
    with pytest.raises(BundleVerificationError, match="size"):
        verify_bundle_contents(manifest, contents)


# --- sprite naming ---------------------------------------------------------------------


def test_a_sprite_name_is_stable_for_one_call_site() -> None:
    assert sprite_name_for(_TENANT, "cs_1") == sprite_name_for(_TENANT, "cs_1")


def test_different_call_sites_get_different_sprites() -> None:
    assert sprite_name_for(_TENANT, "cs_1") != sprite_name_for(_TENANT, "cs_2")


def test_different_tenants_get_different_sprites() -> None:
    """Two tenants must never share a sandbox: one holds the other's suite."""
    other = TenantId(uuid4())
    assert sprite_name_for(_TENANT, "cs_1") != sprite_name_for(other, "cs_1")


def test_a_sprite_name_is_a_valid_sprite_name() -> None:
    """It has to satisfy the artifact contract's own pattern, or nothing can be built."""
    import re

    from valuemaxx.domain.eval.artifact import _SPRITE

    for call_site in ("cs_1", "a" * 200, "Weird/Chars: In Here", "üñïçø∂é"):
        name = sprite_name_for(_TENANT, call_site)
        assert re.match(_SPRITE, name), name
        assert len(name) <= 63


def test_a_sprite_name_does_not_leak_the_call_site() -> None:
    """Sprite names are org-scoped and visible in our own tooling; a customer's
    internal call-site identifier is not something to scatter through it."""
    assert "checkout" not in sprite_name_for(_TENANT, "checkout-fraud-screen")
