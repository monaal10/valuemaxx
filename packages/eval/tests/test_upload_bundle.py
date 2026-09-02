"""Uploading a suite: what gets loaded, and what the check is allowed to claim."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from typing_extensions import override
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.eval import (
    EvalBaseUrlEnv,
    EvalBundleFile,
    EvalBundleManifest,
    EvalEgressTier,
    EvalOutputFormat,
    EvalRunnerSpec,
)
from valuemaxx.domain.eval.repositories import (
    EvalDatasetRepository,
    EvalRecommendationRepository,
)
from valuemaxx.eval.errors import EvalError
from valuemaxx.eval.runner import LaunchResult
from valuemaxx.eval.service import EvalService, UploadedBundle

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from valuemaxx.domain import EvalDataset, EvalRecommendation
    from valuemaxx.eval.sandbox import SandboxLaunchRequest
    from valuemaxx.eval.types import TaskType

_TENANT = TenantId(UUID("11111111-1111-1111-1111-111111111111"))
_CONTENTS = {"promptfooconfig.yaml": b"providers: []\n"}


def _manifest() -> EvalBundleManifest:
    return EvalBundleManifest(
        tenant_id=_TENANT,
        call_site_id="cs_1",
        files=tuple(
            EvalBundleFile(path=p, size_bytes=len(b), sha256=hashlib.sha256(b).hexdigest())
            for p, b in sorted(_CONTENTS.items())
        ),
        spec=EvalRunnerSpec(
            command=("bun", "run", "eval"),
            output_path="out.json",
            output_format=EvalOutputFormat.PROMPTFOO,
            base_urls=(EvalBaseUrlEnv(env_var="ANTHROPIC_BASE_URL", provider="anthropic"),),
            timeout_seconds=900,
        ),
        egress=EvalEgressTier.GATEWAY_ONLY,
        packed_at=datetime(2026, 9, 1, tzinfo=UTC),
    )


class _Loader:
    def __init__(self) -> None:
        self.install: Sequence[str] | None = None

    def load_bundle(
        self,
        manifest: EvalBundleManifest,
        contents: Mapping[str, bytes],
        *,
        install_command: Sequence[str] | None = None,
    ) -> tuple[str, str]:
        del manifest, contents
        self.install = install_command
        return "vmx-abc", "v4"


class _Sandbox:
    def __init__(self, result: LaunchResult) -> None:
        self.result = result
        self.seen: SandboxLaunchRequest | None = None

    def run(self, request: SandboxLaunchRequest) -> LaunchResult:
        self.seen = request
        return self.result


# The same fakes test_service.py uses. Duplicated rather than imported because a
# sibling test module is not importable, and a conftest fixture would be a wider change
# than this one feature warrants.
class _InMemoryDatasetRepo(EvalDatasetRepository):
    def __init__(self) -> None:
        self.rows: dict[tuple[UUID, str], EvalDataset] = {}

    @override
    def upsert(self, tenant_id: TenantId, dataset: EvalDataset) -> None:
        self.rows[(tenant_id, dataset.id)] = dataset

    @override
    def get(self, tenant_id: TenantId, dataset_id: str) -> EvalDataset | None:
        return self.rows.get((tenant_id, dataset_id))


class _InMemoryRecommendationRepo(EvalRecommendationRepository):
    def __init__(self) -> None:
        self.rows: list[tuple[UUID, EvalRecommendation]] = []

    @override
    def upsert(self, tenant_id: TenantId, recommendation: EvalRecommendation) -> None:
        self.rows.append((tenant_id, recommendation))

    @override
    def list_for_incumbent(
        self, tenant_id: TenantId, incumbent_model: str
    ) -> Sequence[EvalRecommendation]:
        return [
            r for (t, r) in self.rows if t == tenant_id and r.incumbent_model == incumbent_model
        ]


class _Validator:
    def is_outcome_reconstructible_from_output(self, task_type: TaskType) -> bool:
        from valuemaxx.eval.types import is_reconstructible_task

        return is_reconstructible_task(task_type)


class _Judge:
    def grade(self, *, prediction: str, reference: str, rubric: str) -> float:
        return 1.0 if prediction == reference else 0.0


class _Provider:
    def count_input_tokens(self, *, model: str, text: str) -> int:
        return len(text.split())

    def sample_output_tokens(self, *, model: str, text: str) -> int:
        return 10


def _service(**over: object) -> EvalService:
    """A service with the injected seams this feature needs, and nothing else."""
    return EvalService(
        dataset_repo=_InMemoryDatasetRepo(),
        recommendation_repo=_InMemoryRecommendationRepo(),
        validator=_Validator(),
        judge=_Judge(),
        provider=_Provider(),
        embedder=None,
        **over,  # type: ignore[arg-type]
    )


def _ok() -> LaunchResult:
    return LaunchResult(exit_code=0, output='{"results":[]}', timed_out=False)


def test_an_upload_with_no_loader_is_refused() -> None:
    """Nowhere to put it is a refusal, not a silent success."""
    with pytest.raises(EvalError, match="nowhere to put"):
        _service().upload_eval_bundle(_manifest(), _CONTENTS)


def test_a_loaded_bundle_becomes_a_pinned_artifact() -> None:
    loader = _Loader()
    result = _service(bundle_loader=loader).upload_eval_bundle(_manifest(), _CONTENTS, check=False)

    assert result.artifact.sprite == "vmx-abc"
    assert result.artifact.checkpoint == "v4"
    assert result.artifact.egress is EvalEgressTier.GATEWAY_ONLY
    assert result.checked is False
    assert result.check_passed is None


def test_an_install_command_is_passed_through() -> None:
    loader = _Loader()
    _service(bundle_loader=loader).upload_eval_bundle(
        _manifest(), _CONTENTS, install_command=("bun", "install"), check=False
    )
    assert loader.install == ("bun", "install")


def test_no_install_command_passes_none_not_an_empty_tuple() -> None:
    """An empty tuple would read as "run nothing" rather than "there is nothing to run",
    and the loader decides whether to open registries at all from this."""
    loader = _Loader()
    _service(bundle_loader=loader).upload_eval_bundle(_manifest(), _CONTENTS, check=False)
    assert loader.install is None


# --- the check ------------------------------------------------------------------------


def _checked(result: LaunchResult) -> UploadedBundle:
    service = _service(
        bundle_loader=_Loader(),
        sandbox_client=_Sandbox(result),
        gateway_url="https://gw.example.com",
    )
    return service.upload_eval_bundle(_manifest(), _CONTENTS)


def test_a_clean_run_passes_the_check() -> None:
    outcome = _checked(_ok())
    assert outcome.checked is True
    assert outcome.check_passed is True


def test_a_non_zero_exit_fails_the_check_and_says_why() -> None:
    """The message has to name the likely cause, because the sandbox is gone by the
    time anyone reads it."""
    outcome = _checked(LaunchResult(exit_code=1, output=None, timed_out=False))
    assert outcome.check_passed is False
    assert "egress" in outcome.check_detail


def test_a_run_that_writes_nothing_fails_the_check() -> None:
    outcome = _checked(LaunchResult(exit_code=0, output=None, timed_out=False))
    assert outcome.check_passed is False
    assert "out.json" in outcome.check_detail


def test_a_timeout_fails_the_check() -> None:
    outcome = _checked(LaunchResult(exit_code=124, output=None, timed_out=True))
    assert outcome.check_passed is False
    assert "finish" in outcome.check_detail


def test_an_unconfigured_check_reports_unknown_never_pass() -> None:
    """ "We could not check" and "it passed" are different facts, and only one of them
    means the suite is ready to run unattended."""
    outcome = _service(bundle_loader=_Loader()).upload_eval_bundle(_manifest(), _CONTENTS)
    assert outcome.checked is True
    assert outcome.check_passed is None
    assert "nothing was run" in outcome.check_detail


def test_a_failed_check_still_keeps_the_artifact() -> None:
    """Discarding a correctly-loaded suite because its first run failed would make
    every fix a full re-upload."""
    outcome = _checked(LaunchResult(exit_code=1, output=None, timed_out=False))
    assert outcome.artifact.checkpoint == "v4"


def test_the_check_disables_the_response_cache() -> None:
    """A cached run reports on responses recorded before the sandbox existed, which
    would pass a check that proves nothing."""
    sandbox = _Sandbox(_ok())
    _service(
        bundle_loader=_Loader(), sandbox_client=sandbox, gateway_url="https://gw.example.com"
    ).upload_eval_bundle(_manifest(), _CONTENTS)
    assert sandbox.seen is not None
    assert sandbox.seen.env["PROMPTFOO_CACHE_ENABLED"] == "false"


def test_the_check_runs_under_the_artifacts_own_policy() -> None:
    """gateway_only means one allow and a terminal deny — the same policy a real run
    gets, or the check would prove the suite works under conditions it never sees."""
    sandbox = _Sandbox(_ok())
    _service(
        bundle_loader=_Loader(), sandbox_client=sandbox, gateway_url="https://gw.example.com"
    ).upload_eval_bundle(_manifest(), _CONTENTS)
    assert sandbox.seen is not None
    rules = sandbox.seen.network_policy["rules"]
    assert rules == [
        {"domain": "gw.example.com", "action": "allow"},
        {"domain": "*", "action": "deny"},
    ]


class _ArtifactRepo:
    """Records what was stored, so the test can assert the loop could find it."""

    def __init__(self) -> None:
        self.stored: list[tuple[object, object]] = []

    def upsert(self, tenant_id: object, artifact: object) -> None:
        self.stored.append((tenant_id, artifact))

    def get_for_call_site(self, tenant_id: object, call_site_id: str) -> object:
        del tenant_id, call_site_id
        return None

    def list_for_tenant(self, tenant_id: object) -> list[object]:
        del tenant_id
        return []


def test_a_loaded_artifact_is_recorded_so_the_loop_can_find_it() -> None:
    """Loading a suite that nothing records leaves a real sprite nobody references and
    an eval gate that never runs."""
    repo = _ArtifactRepo()
    _service(bundle_loader=_Loader(), artifact_repo=repo).upload_eval_bundle(
        _manifest(), _CONTENTS, check=False
    )
    assert len(repo.stored) == 1
    tenant, artifact = repo.stored[0]
    assert tenant == _TENANT
    assert getattr(artifact, "checkpoint", None) == "v4"


def test_the_artifact_is_recorded_even_when_the_check_fails() -> None:
    """The suite is loaded and the checkpoint pinned by then; those are facts whether
    or not the first run was clean. Dropping the record would strand the sprite."""
    repo = _ArtifactRepo()
    service = _service(
        bundle_loader=_Loader(),
        artifact_repo=repo,
        sandbox_client=_Sandbox(LaunchResult(exit_code=1, output=None, timed_out=False)),
        gateway_url="https://gw.example.com",
    )
    outcome = service.upload_eval_bundle(_manifest(), _CONTENTS)
    assert outcome.check_passed is False
    assert len(repo.stored) == 1
