"""Tests for GITHUB-APP — read-only scan + write-to-PR-branch-only model (H12)."""

from __future__ import annotations

import pytest
from valuemaxx.onboarding.capabilities import DiffHunk, ReviewableDiff
from valuemaxx.onboarding.errors import (
    GithubDispatchError,
    GithubScopeError,
    SecretEncounteredError,
)
from valuemaxx.onboarding.github_app import (
    ALLOWED_SCOPES,
    EVAL_WORKFLOW_FILE,
    ReadOnlyGithubApp,
)


def _clean_diff() -> ReviewableDiff:
    return ReviewableDiff(
        hunks=(
            DiffHunk(
                file="outcomes.yaml",
                header="@@ -0,0 +1,1 @@",
                lines=("+version: 1",),
            ),
        )
    )


def test_app_has_no_push_or_write_or_transmit_method() -> None:
    app = ReadOnlyGithubApp(repo_files={"app.py": "x = 1\n"})
    for forbidden in (
        "push",
        "write_file",
        "transmit_contents",
        "upload",
        "exfiltrate",
        "commit",
        "create_blob",
    ):
        assert not hasattr(app, forbidden), f"app must not expose {forbidden}"


def test_app_exposes_only_read_file_and_open_pr() -> None:
    public = {n for n in dir(ReadOnlyGithubApp) if not n.startswith("_")}
    # the only repo-touching methods are read_file (in-process) and open_pr (diff-only)
    assert "read_file" in public
    assert "open_pr" in public


def test_read_file_returns_in_process_content() -> None:
    app = ReadOnlyGithubApp(repo_files={"app.py": "x = 1\n"})
    assert app.read_file("app.py") == "x = 1\n"


def test_assert_scopes_accepts_exact_envelope() -> None:
    app = ReadOnlyGithubApp(repo_files={})
    app.assert_scopes(frozenset({"contents:read", "pull_requests:write"}))  # must not raise


def test_assert_scopes_accepts_subset() -> None:
    app = ReadOnlyGithubApp(repo_files={})
    app.assert_scopes(frozenset({"contents:read"}))  # must not raise


def test_assert_scopes_rejects_excess_scope() -> None:
    app = ReadOnlyGithubApp(repo_files={})
    with pytest.raises(GithubScopeError):
        app.assert_scopes(frozenset({"contents:read", "contents:write"}))
    with pytest.raises(GithubScopeError):
        app.assert_scopes(frozenset({"admin:org"}))


def test_allowed_scopes_is_the_read_pr_write_and_eval_dispatch_envelope() -> None:
    """The envelope grew once, on purpose: installing and starting the eval workflow.

    `workflows:write` is what GitHub requires to create anything under
    `.github/workflows/`, and `actions:write` to dispatch. Nothing else was added, and
    the App gained no new read path or push method along with them.
    """
    assert (
        frozenset({"contents:read", "pull_requests:write", "workflows:write", "actions:write"})
        == ALLOWED_SCOPES
    )


def test_open_pr_writes_only_diff_to_pr_branch() -> None:
    app = ReadOnlyGithubApp(repo_files={"app.py": "x = 1\n"})
    pr = app.open_pr(branch="valuemaxx/onboarding", title="add outcomes", diff=_clean_diff())
    assert pr.branch == "valuemaxx/onboarding"
    # the PR body carries the diff hunks, never the raw repo file contents
    assert "version: 1" in pr.body
    assert "x = 1" not in pr.body


def test_open_pr_rejects_diff_with_secret() -> None:
    leaky = ReviewableDiff.model_construct(
        hunks=(
            DiffHunk.model_construct(
                file="outcomes.yaml",
                header="@@ -0,0 +1,1 @@",
                lines=("+key: sk-ant-api03-PRLEAK0123456789abcdefghijklm",),
            ),
        )
    )
    app = ReadOnlyGithubApp(repo_files={})
    with pytest.raises(SecretEncounteredError):
        app.open_pr(branch="b", title="t", diff=leaky)


def test_dispatch_is_limited_to_one_named_workflow_on_the_default_branch() -> None:
    """The App gains the power to START JOBS in a customer repo. Bound it by type.

    An arbitrary workflow or an arbitrary ref would let anything already in that repo
    be run on our say-so, which is a far larger grant than "run the eval we installed".
    """
    posts: list[tuple[str, dict[str, object]]] = []

    def post(url: str, payload: dict[str, object]) -> None:
        posts.append((url, payload))

    app = ReadOnlyGithubApp({}, default_branch="main")
    app.dispatch_eval_workflow(
        repo="acme/app",
        workflow=EVAL_WORKFLOW_FILE,
        ref="main",
        inputs={"experiment_id": "exp_1"},
        post=post,
    )
    (url, payload) = posts[0]
    assert url.endswith(f"/repos/acme/app/actions/workflows/{EVAL_WORKFLOW_FILE}/dispatches")
    assert payload == {"ref": "main", "inputs": {"experiment_id": "exp_1"}}

    for bad in ({"workflow": "deploy.yml"}, {"ref": "attacker-branch"}):
        with pytest.raises(GithubDispatchError):
            app.dispatch_eval_workflow(
                repo="acme/app",
                workflow=str(bad.get("workflow", EVAL_WORKFLOW_FILE)),
                ref=str(bad.get("ref", "main")),
                inputs={"experiment_id": "exp_1"},
                post=post,
            )


def test_dispatch_inputs_are_a_closed_set() -> None:
    """An open input map is a way to pass arbitrary values into their workflow."""
    app = ReadOnlyGithubApp({}, default_branch="main")
    with pytest.raises(GithubDispatchError, match="unexpected"):
        app.dispatch_eval_workflow(
            repo="acme/app",
            workflow=EVAL_WORKFLOW_FILE,
            ref="main",
            inputs={"experiment_id": "exp_1", "command": "rm -rf /"},
            post=lambda url, payload: None,
        )


def test_the_app_still_has_no_way_to_push_or_transmit_source() -> None:
    """The new scopes must not come with new methods. no_raw_source_exfil stands."""
    surface = {name for name in dir(ReadOnlyGithubApp) if not name.startswith("_")}
    assert surface == {
        "assert_scopes",
        "read_file",
        "open_pr",
        "dispatch_eval_workflow",
    }
