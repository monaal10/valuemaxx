"""The bundle contract — what a customer uploads for us to load into a sandbox.

Every path rule here is enforced on OUR side, not just at pack time. The packer runs
on the customer's machine, so its output is an untrusted input to us: a client that is
buggy, modified, or hostile must not be able to write outside the suite directory.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    MAX_BUNDLE_BYTES,
    MAX_BUNDLE_FILE_BYTES,
    MAX_BUNDLE_FILES,
    EvalBaseUrlEnv,
    EvalBundleFile,
    EvalBundleManifest,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
)

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)
_SHA = "a" * 64


def _spec() -> EvalRunnerSpec:
    return EvalRunnerSpec(
        command=("bun", "run", "eval"),
        output_path="out.json",
        output_format=EvalOutputFormat.PROMPTFOO,
        base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
        timeout_seconds=900,
    )


def _file(path: str = "promptfooconfig.yaml", size: int = 128) -> EvalBundleFile:
    return EvalBundleFile(path=path, size_bytes=size, sha256=_SHA)


def _manifest(**over: object) -> EvalBundleManifest:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "call_site_id": "cs_1",
        "files": (_file(),),
        "spec": _spec(),
        "egress": EvalEgressTier.GATEWAY_ONLY,
        "allowed_hosts": (),
        "packed_at": _NOW,
    }
    kwargs.update(over)
    return EvalBundleManifest(**kwargs)  # type: ignore[arg-type]


def test_a_plain_relative_bundle_is_accepted() -> None:
    manifest = _manifest(files=(_file("promptfooconfig.yaml"), _file("cases/basic.yaml")))
    assert manifest.total_bytes == 256
    assert manifest.test_mode is True


# --- path safety: each of these is a way to write outside the suite directory -------


@pytest.mark.parametrize(
    "path",
    [
        "../outside.yaml",  # climbs out
        "cases/../../outside.yaml",  # climbs out mid-path
        "/etc/passwd",  # absolute
        "//etc/passwd",  # absolute, double slash
        "~/.ssh/id_rsa",  # home expansion
        "C:\\windows\\system32",  # drive letter
        "cases\\basic.yaml",  # backslash separator
        "cases//basic.yaml",  # empty component
        "cases/",  # trailing separator, empty component
        "",  # empty
        ".",  # the directory itself
        "..",  # the parent
        "cases/./basic.yaml",  # a curio component
        "case\x00s.yaml",  # NUL
        "cases/\nbasic.yaml",  # control character
    ],
)
def test_an_unsafe_path_is_refused(path: str) -> None:
    with pytest.raises(ValidationError):
        _manifest(files=(_file(path),))


def test_a_duplicate_path_is_refused() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        _manifest(files=(_file("a.yaml"), _file("a.yaml")))


def test_a_path_differing_only_by_case_is_refused() -> None:
    """macOS and Windows fold case; two such paths are one file after unpacking."""
    with pytest.raises(ValidationError, match="duplicate"):
        _manifest(files=(_file("Config.yaml"), _file("config.yaml")))


# --- caps: an upload must not be able to fill a sandbox -----------------------------


def test_an_empty_bundle_is_refused() -> None:
    with pytest.raises(ValidationError, match="at least one file"):
        _manifest(files=())


def test_a_bundle_over_the_total_cap_is_refused() -> None:
    """Each file is legal on its own; the bundle is not. The per-file cap alone would
    let a thousand legal files add up to something we never agreed to store."""
    count = MAX_BUNDLE_BYTES // MAX_BUNDLE_FILE_BYTES + 1
    files = tuple(_file(f"blob{i}.bin", MAX_BUNDLE_FILE_BYTES) for i in range(count))
    with pytest.raises(ValidationError, match="total"):
        _manifest(files=files)


def test_a_file_over_the_per_file_cap_is_refused() -> None:
    with pytest.raises(ValidationError, match="less than or equal"):
        _manifest(files=(_file("big.bin", MAX_BUNDLE_FILE_BYTES + 1),))


def test_too_many_files_is_refused() -> None:
    files = tuple(_file(f"c{i}.yaml", 1) for i in range(MAX_BUNDLE_FILES + 1))
    with pytest.raises(ValidationError, match="files"):
        _manifest(files=files)


def test_a_negative_size_is_refused() -> None:
    with pytest.raises(ValidationError):
        _file("a.yaml", -1)


def test_a_malformed_digest_is_refused() -> None:
    for bad in ("", "abc", "A" * 64, "g" * 64, _SHA + "a"):
        with pytest.raises(ValidationError):
            EvalBundleFile(path="a.yaml", size_bytes=1, sha256=bad)


# --- the egress tier travels with the upload, under the same rules as the artifact --


def test_gateway_only_may_not_name_hosts() -> None:
    with pytest.raises(ValidationError, match="gateway_only"):
        _manifest(egress=EvalEgressTier.GATEWAY_ONLY, allowed_hosts=("api.acme.com",))


def test_declared_hosts_needs_a_host() -> None:
    with pytest.raises(ValidationError, match="declared_hosts"):
        _manifest(egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=())


def test_a_wildcard_host_is_refused() -> None:
    with pytest.raises(ValidationError, match="hostname"):
        _manifest(egress=EvalEgressTier.DECLARED_HOSTS, allowed_hosts=("*.acme.com",))


def test_the_output_path_must_stay_inside_the_sandbox() -> None:
    """``output_path`` is read back with a filesystem GET after the run. A path that
    climbs out of the working directory turns that read into a read-anything
    primitive against the sandbox, so it is refused where it is declared."""
    for bad in ("../../etc/passwd", "/etc/passwd", "out/../../secrets.json"):
        with pytest.raises(ValidationError):
            EvalRunnerSpec(
                command=("bun", "run", "eval"),
                output_path=bad,
                output_format=EvalOutputFormat.PROMPTFOO,
                base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
                timeout_seconds=900,
            )
