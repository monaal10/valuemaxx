"""REGISTER: project the eval funnel onto the capability registry (§3, §8)."""

from __future__ import annotations

import ast
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
from pydantic import ValidationError
from valuemaxx.capabilities import Mode, Registry, Surface
from valuemaxx.core.eval import GithubInstalledRepo
from valuemaxx.core.ids import TenantId
from valuemaxx.eval.capabilities import (
    ConfirmEvalSuiteInput,
    DiscoverAgentsInput,
    DiscoverSwitchCandidatesInput,
    DiscoverSwitchCandidatesOutput,
    EvalNotWiredError,
    EvaluateSwitchInput,
    EvaluateSwitchOutput,
    RecordEvalRunInput,
    RecordEvalRunOutput,
    RunEvalFunnelInput,
    bind_runtime,
    record_eval_run_handler,
    register,
)
from valuemaxx.eval.errors import EvalSuiteNotInstalledError

if TYPE_CHECKING:
    from valuemaxx.core.eval import EvalRepoBinding
    from valuemaxx.eval.service import EvalService


_EXPECTED = {
    "discover_agents",
    "discover_switch_candidates",
    "estimate_switch_cost",
    "evaluate_switch",
    "import_promptfoo_suite",
    "run_eval_funnel",
    "run_automatic_eval_funnel",
    "get_recommendation",
    "approve_gate",
    "confirm_eval_suite",
    "link_github_installation",
}


def _registry() -> Registry:
    reg = Registry()
    register(reg)
    return reg


# ---------------------------------------------------------------- register


def test_register_adds_every_capability() -> None:
    """register adds exactly the four eval capabilities (discover/run/get/approve)."""
    names = {spec.name for spec in _registry().all()}
    assert names == _EXPECTED


def test_run_eval_funnel_is_async_job() -> None:
    """The full funnel is a long-running async_job (job_id + status poll), not request/response."""
    spec = next(s for s in _registry().all() if s.name == "run_eval_funnel")
    assert spec.mode is Mode.ASYNC_JOB


def test_automatic_eval_funnel_is_async_job() -> None:
    spec = next(s for s in _registry().all() if s.name == "run_automatic_eval_funnel")
    assert spec.mode is Mode.ASYNC_JOB


def test_run_eval_accepts_a_positive_p95_latency_factor() -> None:
    request = RunEvalFunnelInput(
        tenant_id=str(uuid4()),
        incumbent_model="pro",
        candidate_model="flash",
        candidate_provider="deepseek",
        candidate_secret_ref="DEEPSEEK_API_KEY",
        label_source="llm_judge",
        max_latency_factor=Decimal("1.05"),
    )

    assert request.max_latency_factor == Decimal("1.05")


def test_run_eval_rejects_a_nonpositive_latency_factor() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        RunEvalFunnelInput(
            tenant_id=str(uuid4()),
            incumbent_model="pro",
            candidate_model="flash",
            candidate_provider="deepseek",
            candidate_secret_ref="DEEPSEEK_API_KEY",
            label_source="llm_judge",
            max_latency_factor=Decimal("0"),
        )


def test_discover_agents_is_request_response() -> None:
    """discover_agents is a synchronous request/response capability."""
    spec = next(s for s in _registry().all() if s.name == "discover_agents")
    assert spec.mode is Mode.REQUEST_RESPONSE


def test_discover_switch_candidates_projects_the_runtime_shortlist() -> None:
    """The pricebook-driven shortlist is reachable through every standard surface."""
    from unittest.mock import Mock

    service = Mock()
    candidate = Mock(
        candidate_provider="deepseek",
        candidate_model="deepseek-chat",
        incumbent_usd=Decimal("2.50"),
        candidate_usd=Decimal("0.50"),
        pct_change=Decimal("-80"),
        event_count=20,
    )
    service.discover_switch_candidates.return_value = (candidate,)
    registry = _registry()
    bind_runtime(registry, service)
    cap = next(c for c in registry.all() if c.name == "discover_switch_candidates")

    output = cast(
        "DiscoverSwitchCandidatesOutput",
        cap.handler(
            DiscoverSwitchCandidatesInput(
                tenant_id=str(uuid4()), incumbent_model="expensive", limit=3
            )
        ),
    )

    assert output.found == 1
    assert output.candidates[0].provider == "deepseek"
    assert output.candidates[0].model == "deepseek-chat"
    assert output.candidates[0].pct_change == "-80"


def test_get_recommendation_includes_notify_surface() -> None:
    """get_recommendation is projected onto NOTIFY (digests) as well as API/MCP/CLI."""
    spec = next(s for s in _registry().all() if s.name == "get_recommendation")
    assert Surface.NOTIFY in spec.surfaces


def test_approve_gate_is_request_response() -> None:
    """approve_gate (the human cost-gate sign-off) is request/response."""
    spec = next(s for s in _registry().all() if s.name == "approve_gate")
    assert spec.mode is Mode.REQUEST_RESPONSE


def test_every_capability_has_description_and_examples() -> None:
    """Every capability carries a non-empty description and at least one example (§3)."""
    for spec in _registry().all():
        assert spec.description.strip()
        assert len(spec.examples) >= 1


def test_register_is_idempotent_per_registry() -> None:
    """Registering twice on the SAME registry raises (no silent duplicate)."""
    from valuemaxx.capabilities import DuplicateCapabilityError

    reg = Registry()
    register(reg)
    try:
        register(reg)
    except DuplicateCapabilityError:
        pass
    else:  # pragma: no cover - the assertion below makes intent explicit
        raise AssertionError("re-registering on the same registry should raise")


# ---------------------------------------------------------------- wiring (late-bound runtime)


def test_handler_before_bind_runtime_raises() -> None:
    """Invoking a handler before the EvalService is bound raises, never silently no-ops."""
    reg = Registry()
    register(reg)
    handler = next(s for s in reg.all() if s.name == "discover_agents").handler
    with pytest.raises(EvalNotWiredError, match="not wired"):
        handler(DiscoverAgentsInput(call_sites=(), prompts=()))


def test_bind_runtime_without_register_raises() -> None:
    """bind_runtime on a registry that never registered the eval caps raises (no holder)."""
    reg = Registry()
    with pytest.raises(EvalNotWiredError, match="call register"):
        bind_runtime(reg, service=None)  # type: ignore[arg-type]  # exercising the missing-holder guard


# ---------------------------------------------------------------- import discipline


def test_eval_imports_no_surface_or_store() -> None:
    """AST: NO eval source imports fastapi/typer/mcp, a concrete store, or tiktoken (§3).

    A logic package must not know how it is served, must not import a concrete store,
    and must never import tiktoken for cost. Scans every eval source file.
    """
    banned_roots = {"fastapi", "typer", "mcp", "tiktoken"}
    banned_modules = {"valuemaxx.store"}
    eval_src = Path(register.__code__.co_filename).resolve().parent
    offenders: list[str] = []
    for py in eval_src.rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            roots: set[str] = set()
            modules: set[str] = set()
            if isinstance(node, ast.Import):
                for alias in node.names:
                    roots.add(alias.name.split(".")[0])
                    modules.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
                modules.add(node.module)
            if roots & banned_roots or any(
                m == b or m.startswith(f"{b}.") for m in modules for b in banned_modules
            ):
                offenders.append(f"{py.name}: {sorted(roots | modules)}")
    assert not offenders, f"eval imports a forbidden surface/store/tiktoken: {offenders}"


def test_holders_do_not_outlive_their_registry() -> None:
    """A holder keyed by `id()` survives its registry and poisons the next one.

    CPython recycles memory addresses, so a garbage-collected `Registry` used to leave a
    stale holder at the same id — a brand-new registry then looked already-registered
    and the "not wired" guard stopped firing. That is order-dependent by construction
    (it depends on allocation, so it reproduced in CI and not locally) and it failed a
    release gate. Weak keys make the entry die with the object it describes.
    """
    import gc

    from valuemaxx.eval.capabilities import _HOLDERS  # pyright: ignore[reportPrivateUsage]

    registry = Registry()
    register(registry)
    assert registry in _HOLDERS

    # Identity, not count: under coverage tracing the interpreter holds extra frame
    # references, so the object may outlive the `del`. What must hold either way is
    # that the entry is keyed by the OBJECT — a recycled `id()` can no longer collide,
    # which is the actual bug. (Asserting `len == 0` fails under `pytest --cov`, which
    # is precisely the CI condition that exposed the original flake.)
    del registry
    gc.collect()
    fresh = Registry()
    assert fresh not in _HOLDERS


# --- evaluate_switch: the optimization verdict as a callable capability ------


def _switch_body(**over: object) -> dict[str, object]:
    body: dict[str, object] = {
        "tenant_id": str(uuid4()),
        "incumbent_usd": "82400",
        "candidate_usd": "31200",
        "incumbent_outcomes": 4218,
        "margin": 0.01,
    }
    body.update(over)
    return body


def _call_switch(body: dict[str, object]) -> EvaluateSwitchOutput:
    """Drive the registered capability through its own handler.

    Going via `registry.all()` returns a generic `BaseModel`, so every field read
    would be untyped — the assertions would still pass while checking nothing about
    the shape. The registration itself is asserted separately.
    """
    registry = Registry()
    register(registry)
    cap = next(c for c in registry.all() if c.name == "evaluate_switch")
    assert cap.input_model is EvaluateSwitchInput
    return cast("EvaluateSwitchOutput", cap.handler(EvaluateSwitchInput.model_validate(body)))


def test_evaluate_switch_is_registered_and_returns_cost_per_outcome() -> None:
    """The verdict must be reachable as a capability, not just as a Python function.

    Everything a user can see arrives through the registry — API route, MCP tool and
    CLI are all projections of it. A module nothing registers is unreachable no
    matter how correct it is, which was this loop's actual state.
    """
    registry = Registry()
    register(registry)
    assert any(c.name == "evaluate_switch" for c in registry.all())

    out = _call_switch(_switch_body())

    assert out.incumbent_cost_per_outcome == "19.54"
    assert out.candidate_cost_per_outcome == "7.40"
    assert out.causal_evidence == "observational"
    assert out.safe_to_switch is False


def test_evaluate_switch_answers_what_the_experiment_would_cost() -> None:
    """The actionable question is the MARGIN's price, not a fixed threshold.

    Sample size scales as 1/margin^2, so "9,308 per arm" is not a property of the
    product — it is the price of a 1-point claim. A team willing to accept a 3-point
    drop needs ~1,035. Telling a user only the first number reads as "you are too
    small for this"; showing the trade lets them choose a bar they can actually
    afford to prove.
    """
    out = _call_switch(_switch_body(baseline_rate=0.082))

    prices = {row.margin_pp: row.n_per_arm for row in out.margin_options}
    assert prices[1.0] == 9_308
    assert prices[3.0] < prices[1.0]
    assert prices[5.0] < prices[3.0]


def test_evaluate_switch_carries_a_powered_experiment_through_to_the_verdict() -> None:
    """With real arms and enough units, the capability reports the upgraded evidence."""
    out = _call_switch(
        _switch_body(
            candidate_successes=1_000,
            candidate_n=12_400,
            incumbent_successes=1_020,
            incumbent_n=12_400,
        )
    )

    assert out.causal_evidence == "randomized"
    assert out.safe_to_switch is True
    assert out.outcome_decided is True


def test_evaluate_switch_reports_the_shortfall_when_underpowered() -> None:
    """An undecided run must say how far short it fell, not merely that it failed."""
    out = _call_switch(
        _switch_body(
            candidate_successes=16,
            candidate_n=200,
            incumbent_successes=17,
            incumbent_n=200,
        )
    )

    assert out.outcome_decided is False
    assert out.causal_evidence == "observational"
    assert out.required_n_per_arm is not None
    assert out.required_n_per_arm > 200


# ------------------------------------------------- record_eval_run (ingest)


def _run_body(
    *, incumbent: list[bool], candidate: list[bool], **over: object
) -> RecordEvalRunInput:
    def arm(variant: str, results: list[bool]) -> dict[str, object]:
        return {
            "variant": variant,
            "cases": [
                {
                    "case_id": f"c{i}",
                    "passed": ok,
                    "assertions": [{"kind": "deterministic", "passed": ok}],
                }
                for i, ok in enumerate(results)
            ],
        }

    body: dict[str, object] = {
        "tenant_id": str(uuid4()),
        "job_id": "job_1",
        "result": {
            "tenant_id": str(uuid4()),
            "job_id": "job_1",
            "arms": [arm("incumbent", incumbent), arm("candidate", candidate)],
        },
        "served_counts": {"incumbent": 4, "candidate": 4},
    }
    body.update(over)
    # Validated in JSON mode, as the API projection does: the nested result is a strict
    # model, so a Python list never coerces to a tuple field while a JSON array does.
    return RecordEvalRunInput.model_validate_json(json.dumps(body))


def _record(body: RecordEvalRunInput) -> RecordEvalRunOutput:
    return record_eval_run_handler(body)


def test_recording_a_run_is_not_a_capability() -> None:
    """Its caller is a runner in a customer's CI, which has no API key to present.

    It is a fixed transport route authenticated by the job token instead; a capability
    projection would 401 the only client that will ever call it.
    """
    assert not any(c.name == "record_eval_run" for c in _registry().all())


def test_a_paired_run_reports_both_rates_and_its_rung() -> None:
    out = _record(
        _run_body(incumbent=[True, True, True, False], candidate=[True, True, False, False])
    )
    assert out.decided is True
    assert out.paired_cases == 4
    assert out.incumbent_pass_rate == "0.75"
    assert out.candidate_pass_rate == "0.50"
    # Exact checks the customer authored, so the customer_eval rung - still directional.
    assert out.label_source == "customer_eval"
    assert out.grade == "directional"


def test_an_arm_the_gateway_never_served_is_refused_at_ingest() -> None:
    """The last place to catch a harness cache we did not know to switch off."""
    out = _record(
        _run_body(
            incumbent=[True, True],
            candidate=[True, True],
            served_counts={"incumbent": 4, "candidate": 0},
        )
    )
    assert out.decided is False
    assert out.not_evaluated == "arm_unserved"
    assert out.incumbent_pass_rate is None


def test_a_rubric_graded_suite_reports_the_judge_rung() -> None:
    body = _run_body(incumbent=[True], candidate=[True])
    payload = body.model_dump(mode="json")
    for arm_payload in payload["result"]["arms"]:
        arm_payload["cases"][0]["assertions"][0]["kind"] = "rubric"
    out = record_eval_run_handler(RecordEvalRunInput.model_validate_json(json.dumps(payload)))
    assert out.label_source == "llm_judge"
    assert out.grade == "directional"


# ------------------------------------------------- confirm_eval_suite


class _Installs:
    """What the GitHub App installation reported for one repository."""

    def __init__(self, *, installed: bool = True) -> None:
        self.installed = installed

    def get_by_name(self, tenant_id: TenantId, repository: str) -> GithubInstalledRepo | None:
        del tenant_id
        if not self.installed:
            return None
        return GithubInstalledRepo(
            tenant_id=TenantId(uuid4()),
            repository=repository,
            repository_id="12345",
            default_branch="trunk",
            installation_id="77",
            installed_at=datetime(2026, 9, 1, tzinfo=UTC),
        )


class _Bindings:
    def __init__(self) -> None:
        self.written: list[EvalRepoBinding] = []

    def upsert(self, tenant_id: TenantId, binding: EvalRepoBinding) -> None:
        del tenant_id
        self.written.append(binding)

    def get_for_call_site(self, tenant_id: TenantId, call_site_id: str) -> EvalRepoBinding | None:
        del tenant_id
        return next((b for b in self.written if b.call_site_id == call_site_id), None)


def _service_with(bindings: _Bindings | None, *, installed: bool = True) -> EvalService:
    """A service wired with just the two seams the confirm reads and writes."""
    from unittest.mock import Mock

    return cast(
        "EvalService",
        Mock(repo_binding_repo=bindings, github_installs=_Installs(installed=installed)),
    )


def _confirm_body(**over: object) -> dict[str, object]:
    body: dict[str, object] = {
        "tenant_id": str(uuid4()),
        "call_site_id": "cs_1",
        "repository": "acme/app",
        "command": ["bun", "run", "eval"],
        "output_path": "out.json",
        "output_format": "promptfoo",
        "base_urls": [{"env_var": "ANTHROPIC_BASE_URL", "provider": "anthropic"}],
        "timeout_seconds": 1800,
    }
    body.update(over)
    return body


def _confirm(bindings: _Bindings, *, installed: bool = True, **over: object) -> object:
    registry = _registry()
    service = _service_with(bindings, installed=installed)
    bind_runtime(registry, service)
    cap = next(c for c in registry.all() if c.name == "confirm_eval_suite")
    return cap.handler(ConfirmEvalSuiteInput.model_validate_json(json.dumps(_confirm_body(**over))))


def test_confirming_a_suite_writes_the_binding_a_dispatch_needs() -> None:
    """Nothing can be dispatched until a human says which repo and which command."""
    bindings = _Bindings()
    _confirm(bindings)
    (written,) = bindings.written
    # Both resolved from the installation, not taken from the caller.
    assert written.repository_id == "12345"
    assert written.default_branch == "trunk"
    assert written.spec.command == ("bun", "run", "eval")
    assert written.spec.base_urls[0].env_var == "ANTHROPIC_BASE_URL"


def test_a_repository_must_be_owner_slash_name() -> None:
    """Dispatch and the OIDC check both parse it; a bare name matches neither."""
    with pytest.raises(ValidationError):
        _confirm(_Bindings(), repository="app")


def test_confirming_without_a_store_refuses_rather_than_dropping_it() -> None:
    """A confirmation that silently vanished is worse than one that failed loudly."""
    registry = _registry()
    bind_runtime(registry, _service_with(None))
    cap = next(c for c in registry.all() if c.name == "confirm_eval_suite")
    with pytest.raises(EvalNotWiredError):
        cap.handler(ConfirmEvalSuiteInput.model_validate_json(json.dumps(_confirm_body())))


def test_a_repository_the_app_is_not_installed_on_cannot_be_confirmed() -> None:
    """That binding could never be dispatched to, so storing it would be a lie."""
    with pytest.raises(EvalSuiteNotInstalledError):
        _confirm(_Bindings(), installed=False)


def test_linking_an_installation_records_every_repository_it_covers() -> None:
    """The only place the tenant link is made; a webhook cannot make it."""
    from valuemaxx.eval.capabilities import LinkGithubInstallationInput

    class _Store:
        def __init__(self) -> None:
            self.written: list[GithubInstalledRepo] = []

        def upsert(self, tenant_id: TenantId, repo: GithubInstalledRepo) -> None:
            del tenant_id
            self.written.append(repo)

        def get_by_name(self, tenant_id: TenantId, repository: str) -> None:
            del tenant_id, repository
            return None

    from unittest.mock import Mock

    store = _Store()
    registry = _registry()
    bind_runtime(registry, cast("EvalService", Mock(github_installs=store)))
    cap = next(c for c in registry.all() if c.name == "link_github_installation")
    out = cap.handler(
        LinkGithubInstallationInput(
            tenant_id=str(uuid4()),
            event=json.dumps(
                {
                    "action": "created",
                    "installation": {"id": 77},
                    "repositories": [{"id": 12345, "full_name": "acme/app"}],
                }
            ),
        )
    )
    assert [r.repository_id for r in store.written] == ["12345"]
    assert out.repositories == ("acme/app",)  # type: ignore[attr-defined]
