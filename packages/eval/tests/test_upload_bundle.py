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
    from collections.abc import Callable, Mapping, Sequence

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


class _CheckPolicies:
    def __init__(self) -> None:
        self.published: list[dict[str, object]] = []
        self.withdrawn = 0

    def publish(self, policy: object) -> None:
        assert isinstance(policy, dict)
        self.published.append(dict(policy))  # type: ignore[arg-type]

    def withdraw(self) -> None:
        self.withdrawn += 1


def _fixed_key(key: str | None) -> Callable[[TenantId, str], str | None]:
    def resolve(_tenant: TenantId, _provider: str) -> str | None:
        return key

    return resolve


def _checked_with(
    policies: _CheckPolicies,
    *,
    key: str | None = "sk-ant-stored",
    result: LaunchResult | None = None,
) -> UploadedBundle:
    service = _service(
        bundle_loader=_Loader(),
        sandbox_client=_Sandbox(result or _ok()),
        gateway_url="https://gw.example.com",
        check_policies=policies,
        resolve_provider_key=_fixed_key(key),
    )
    return service.upload_eval_bundle(_manifest(), _CONTENTS)


def test_the_check_publishes_an_arm_so_the_gateway_attaches_the_key() -> None:
    """A sandbox holds no credentials. Without this the check can only ever report an
    authentication failure, which reads as "your suite is broken" for a suite that is
    perfectly fine."""
    policies = _CheckPolicies()
    outcome = _checked_with(policies)

    assert outcome.check_passed is True
    assert len(policies.published) == 1
    published = policies.published[0]
    assert published["providerKey"] == "sk-ant-stored"
    # ONE arm, patching nothing: a check asks whether the suite runs at all, not
    # whether a candidate holds up, so there is no model to swap.
    assert published["arms"] == [{"variant": "incumbent", "patch": {}}]


def test_the_check_token_is_unguessable_and_fresh_each_run() -> None:
    """The arm address used to be the literal `/x/check/...`. That was harmless while
    nothing rode on it, but the gateway now attaches the customer's provider key to
    whatever presents a matching token — so a guessable one would hand that key to
    anyone who typed the path."""
    first, second = _CheckPolicies(), _CheckPolicies()
    _checked_with(first)
    _checked_with(second)

    token_a = first.published[0]["jobToken"]
    token_b = second.published[0]["jobToken"]
    assert isinstance(token_a, str)
    assert token_a != "check"
    assert len(token_a) >= 32
    assert token_a != token_b


def test_the_check_policy_is_withdrawn_afterwards() -> None:
    """The key lives in the gateway for one run, not until the next deploy."""
    policies = _CheckPolicies()
    _checked_with(policies)
    assert policies.withdrawn == 1


def test_the_check_policy_is_withdrawn_even_when_the_run_explodes() -> None:
    class _Boom:
        def run(self, request: object) -> LaunchResult:
            del request
            raise EvalError("sandbox died")

    policies = _CheckPolicies()
    service = _service(
        bundle_loader=_Loader(),
        sandbox_client=_Boom(),
        gateway_url="https://gw.example.com",
        check_policies=policies,
        resolve_provider_key=_fixed_key("sk"),
    )
    outcome = service.upload_eval_bundle(_manifest(), _CONTENTS)
    assert outcome.check_passed is False
    assert policies.withdrawn == 1


def test_a_failing_check_with_no_key_says_that_is_why() -> None:
    """Otherwise the customer reads "your suite exited 1" and goes looking at their
    suite, when the real answer is that nobody has saved a provider key yet."""
    policies = _CheckPolicies()
    outcome = _checked_with(
        policies, key=None, result=LaunchResult(exit_code=1, output=None, timed_out=False)
    )
    assert outcome.check_passed is False
    assert "No provider key was attached" in outcome.check_detail
    assert "providerKey" not in policies.published[0]


def test_a_passing_check_does_not_nag_about_keys() -> None:
    policies = _CheckPolicies()
    outcome = _checked_with(policies)
    assert "No provider key" not in outcome.check_detail


# --- the upload refuses a secret, because nobody else is enforcing it now ------------


def _upload(files: dict[str, bytes]) -> object:
    """Drive the capability handler, which is where the refusal lives."""
    import base64
    import hashlib

    from valuemaxx.eval.capabilities import (
        UploadedBundleFile,
        UploadEvalBundleInput,
        _refuse_secret_bearing_files,
    )

    del UploadedBundleFile, UploadEvalBundleInput, base64, hashlib
    return _refuse_secret_bearing_files(files)


def test_an_uploaded_secret_is_refused_by_name() -> None:
    """The packer used to refuse on the customer's machine. An agent does that job now,
    and an instruction in a prompt is not a guarantee — we are the ones who would hold
    the credential, so the check has to be on our side."""
    with pytest.raises(ValueError, match=r"helper\.ts"):
        _upload(
            {
                "promptfooconfig.yaml": b"providers: []\n",
                "helper.ts": b'const k = "sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"\n',
            }
        )


def test_a_clean_bundle_passes() -> None:
    _upload({"promptfooconfig.yaml": b"providers: []\n", "cases/a.yaml": b"x: 1\n"})


def test_a_lockfile_is_not_scanned() -> None:
    """Wall-to-wall integrity digests, which no entropy heuristic can tell from
    credentials. Dropping it would change what the install resolves, so it travels
    unscanned and the filename rules guard it instead."""
    _upload(
        {
            "promptfooconfig.yaml": b"x: 1\n",
            "bun.lock": b'"sha512-B1Vu9kQ2xLmNpQ4rT7wYzA3sDfGhJkLmNpQrStUvWxYz01234567=="\n',
        }
    )


def test_a_binary_fixture_is_skipped_not_refused() -> None:
    """Undecodable bytes cannot be scanned, and a fixture is a legitimate part of a
    suite."""
    _upload({"promptfooconfig.yaml": b"x: 1\n", "fixtures/audio.bin": b"\xff\xfe\x00"})


def test_the_refusal_names_the_file_and_does_not_offer_to_redact() -> None:
    """A suite we quietly edited is not the customer's suite, and every result it
    produced afterwards would describe code they never wrote."""
    with pytest.raises(ValueError, match="secret-shaped") as caught:
        _upload({"setup.ts": b'k = "sk-ant-api03-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"\n'})
    assert "setup.ts" in str(caught.value)
    assert "not redact" in str(caught.value)
