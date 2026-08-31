"""Finding a customer's existing eval suites without asking them a question."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from valuemaxx.onboarding.eval_scan import (
    base_url_envs_for,
    discover_eval_suites,
    providers_in,
)

if TYPE_CHECKING:
    from pathlib import Path


def _vibechk_shaped(root: Path) -> None:
    """A repo laid out the way vibechk actually is: per-prompt suites, a bun script."""
    for name in ("filter-content", "personality-profile"):
        suite = root / "src" / "workflows" / "prompts" / name
        suite.mkdir(parents=True)
        (suite / "promptfoo.eval.yaml").write_text("providers:\n  - id: anthropic:messages:x\n")
    (root / "package.json").write_text(
        json.dumps({"scripts": {"eval": "bun scripts/run-prompt-evals.ts", "build": "tsc"}})
    )
    (root / "bun.lock").write_text("")


def test_a_repo_with_no_evals_proposes_nothing(tmp_path: Path) -> None:
    """Silence is the honest answer; a fabricated suite would be worse than none."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x = 1\n")
    assert discover_eval_suites(tmp_path) == ()


def test_every_promptfoo_config_is_collected_into_one_candidate(tmp_path: Path) -> None:
    """vibechk has a suite per prompt directory, so discovery must find a SET."""
    _vibechk_shaped(tmp_path)
    (candidate,) = discover_eval_suites(tmp_path)
    assert candidate.harness == "promptfoo"
    assert candidate.config_files == (
        "src/workflows/prompts/filter-content/promptfoo.eval.yaml",
        "src/workflows/prompts/personality-profile/promptfoo.eval.yaml",
    )


def test_the_command_comes_from_their_own_script_and_lockfile(tmp_path: Path) -> None:
    """We run THEIR command. Guessing `npx promptfoo` would skip their wrapper."""
    _vibechk_shaped(tmp_path)
    (candidate,) = discover_eval_suites(tmp_path)
    assert candidate.command == ("bun", "run", "eval")


def test_the_package_manager_follows_the_lockfile(tmp_path: Path) -> None:
    _vibechk_shaped(tmp_path)
    (tmp_path / "bun.lock").unlink()
    (tmp_path / "pnpm-lock.yaml").write_text("")
    (candidate,) = discover_eval_suites(tmp_path)
    assert candidate.command == ("pnpm", "run", "eval")


def test_a_suite_with_no_runnable_script_is_still_reported(tmp_path: Path) -> None:
    """Finding the suite is useful even when a human must supply the command."""
    suite = tmp_path / "evals"
    suite.mkdir()
    (suite / "promptfooconfig.yaml").write_text("providers: []\n")
    (candidate,) = discover_eval_suites(tmp_path)
    assert candidate.config_files == ("evals/promptfooconfig.yaml",)
    assert candidate.command is None


def test_a_python_harness_is_recognised_by_its_import(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_quality.py").write_text(
        "from deepeval import assert_test\n\n\ndef test_x() -> None: ...\n"
    )
    (candidate,) = discover_eval_suites(tmp_path)
    assert candidate.harness == "deepeval"
    assert candidate.config_files == ("tests/test_quality.py",)


def test_discovery_proposes_and_never_concludes(tmp_path: Path) -> None:
    """Mirrors discover.py shipping every cluster unconfirmed: a human names it."""
    _vibechk_shaped(tmp_path)
    (candidate,) = discover_eval_suites(tmp_path)
    assert candidate.confirmed is False
    assert candidate.evidence


def test_vendored_and_hidden_directories_are_not_searched(tmp_path: Path) -> None:
    """A dependency's own promptfoo fixtures are not the customer's eval suite."""
    for parent in ("node_modules", ".git", ".venv"):
        vendored = tmp_path / parent / "somepkg"
        vendored.mkdir(parents=True)
        (vendored / "promptfooconfig.yaml").write_text("providers: []\n")
    assert discover_eval_suites(tmp_path) == ()


def test_a_vendored_tree_is_pruned_rather_than_walked(tmp_path: Path) -> None:
    """Filtering after the walk still descends into node_modules first.

    On a real repository that is the difference between seconds and minutes, and it is
    why `find-evals` hung on vibechk. The marker file below sits somewhere only a
    non-pruning walk would reach.
    """
    deep = tmp_path / "node_modules" / "pkg" / "nested" / "deeper"
    deep.mkdir(parents=True)
    (deep / "promptfooconfig.yaml").write_text("providers: []\n")
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals" / "promptfooconfig.yaml").write_text("providers: []\n")

    (candidate,) = discover_eval_suites(tmp_path)
    assert candidate.config_files == ("evals/promptfooconfig.yaml",)


def test_the_provider_a_suite_calls_is_read_from_its_own_config() -> None:
    """The operator should not have to look up an env-var convention we can see."""
    config = "providers:\n  - id: anthropic:messages:claude-opus-4-6\n"
    assert providers_in(config) == ("anthropic",)
    assert base_url_envs_for(providers_in(config)) == (("ANTHROPIC_BASE_URL", "anthropic"),)


def test_googles_provider_prefix_maps_to_the_gateway_route_name() -> None:
    """promptfoo says `google`; the gateway route is `gemini`. They must not drift."""
    assert providers_in("providers:\n  - id: google:gemini-3-pro\n") == ("gemini",)
    assert base_url_envs_for(("gemini",)) == (("GOOGLE_GEMINI_BASE_URL", "gemini"),)


def test_a_templated_provider_is_left_for_the_human() -> None:
    """A config that names its model at run time gives us nothing to propose.

    Proposing a guess would send the suite's calls to the wrong gateway route, which
    reads as the candidate failing rather than as a misconfiguration.
    """
    assert providers_in("providers:\n  - id: '{{env.MODEL}}'\n") == ()


def test_one_provider_named_twice_is_proposed_once() -> None:
    config = "providers:\n  - id: openai:gpt-5\n  - id: openai:gpt-5-mini\n"
    assert providers_in(config) == ("openai",)
