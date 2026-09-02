"""GITHUB-APP — read-only scan + write-to-PR-branch-only model (design §7 / H12).

The optional server-side execution mode runs as a GitHub App scoped to
``contents: read`` + ``pull_requests: write`` only. The "emit a diff, not the
codebase" guarantee is **mechanical, not intentional**: :class:`ReadOnlyGithubApp`
exposes exactly two repo-touching operations —

* :meth:`ReadOnlyGithubApp.read_file` — reads a file **in-process** (the scanner
  needs source to parse); the content never leaves the box through this object, and
* :meth:`ReadOnlyGithubApp.open_pr` — opens a PR whose body carries ONLY the bounded
  :class:`~valuemaxx.onboarding.capabilities.ReviewableDiff` hunks, never raw file
  contents.

There is deliberately **no** ``push`` / ``write_file`` / ``transmit_contents`` /
``upload`` method — the type has no tool that can exfiltrate raw source off-box (the
``no_raw_source_exfil`` guardrail). :meth:`ReadOnlyGithubApp.assert_scopes` rejects
any scope outside :data:`ALLOWED_SCOPES`, and :meth:`open_pr` runs the diff through
:func:`~valuemaxx.onboarding.redact.assert_no_secret` before it opens.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Protocol

from valuemaxx.domain.eval import EVAL_WORKFLOW_FILENAME
from valuemaxx.onboarding.capabilities import PullRequest
from valuemaxx.onboarding.errors import GithubDispatchError, GithubScopeError
from valuemaxx.onboarding.redact import assert_no_secret

if TYPE_CHECKING:
    from collections.abc import Mapping

    from valuemaxx.onboarding.capabilities import ReviewableDiff


class WorkflowDispatcher(Protocol):
    """Posts one dispatch request. Injected so this module imports no HTTP client."""

    def __call__(self, url: str, payload: dict[str, object]) -> None: ...


# The only scopes the server-side onboarding GitHub App may hold (H12).
#
# `workflows:write` and `actions:write` are a DELIBERATE expansion, and a real one: the
# App moves from reading and proposing to installing a workflow file and starting jobs
# in a customer's repository. GitHub requires the dedicated `workflows` permission to
# create anything under `.github/workflows/`, and `actions:write` to dispatch. They are
# listed here so the change is reviewed rather than assumed, and everything outside the
# list is still refused.
#
# The expansion adds no READ path and no push method — `no_raw_source_exfil` is
# unchanged, and `github_dispatch_envelope` pins what dispatch may reach.
ALLOWED_SCOPES: Final[frozenset[str]] = frozenset(
    {"contents:read", "pull_requests:write", "workflows:write", "actions:write"}
)

# The one workflow this App may start. Not a default — the only permitted value, and
# the SAME constant the dispatch authorization checks an OIDC token's workflow_ref
# against. Two copies would let the installed file and the token policy disagree, and
# the failure mode is a workflow that installs fine and can never mint a token.
EVAL_WORKFLOW_FILE: Final[str] = EVAL_WORKFLOW_FILENAME

# The inputs that workflow accepts. A closed set: an open input map would be a way to
# pass arbitrary values into a job running in the customer's own environment.
#
# The job TOKEN is deliberately not among them. workflow_dispatch inputs are visible in
# the Actions UI to anyone who can read the repository, and that token authorizes the
# gateway to serve a candidate configuration. The workflow proves who it is with an
# OIDC token instead and receives the job token over TLS in the response.
DISPATCH_INPUTS: Final[frozenset[str]] = frozenset({"experiment_id"})


class ReadOnlyGithubApp:
    """A GitHub App with a read-only repo surface and a diff-only write surface.

    Construct with the in-process file map the scanner reads. The object exposes no
    method that can write to the repo or transmit raw file contents off-box; its only
    write path is :meth:`open_pr`, which carries the reviewable diff and nothing else.
    """

    def __init__(self, repo_files: Mapping[str, str], *, default_branch: str = "main") -> None:
        self._repo_files = dict(repo_files)
        self._default_branch = default_branch

    def assert_scopes(self, scopes: frozenset[str]) -> None:
        """Raise :class:`GithubScopeError` if ``scopes`` exceeds the allowed envelope."""
        excess = scopes - ALLOWED_SCOPES
        if excess:
            raise GithubScopeError(
                f"requested scopes {sorted(excess)} exceed the read-only / PR-write "
                f"envelope {sorted(ALLOWED_SCOPES)}"
            )

    def read_file(self, path: str) -> str:
        """Read a repo file IN-PROCESS (for the scanner). Returns '' for a missing path."""
        return self._repo_files.get(path, "")

    def open_pr(self, *, branch: str, title: str, diff: ReviewableDiff) -> PullRequest:
        """Open a PR on ``branch`` whose body is ONLY the diff hunks (no raw source).

        Every hunk line is asserted secret-free first; a surviving secret raises
        :class:`~valuemaxx.onboarding.errors.SecretEncounteredError`. The body is built
        purely from the diff — repo file contents are never embedded.
        """
        body_lines: list[str] = []
        for hunk in diff.hunks:
            assert_no_secret(hunk.file)
            assert_no_secret(hunk.header)
            body_lines.append(f"--- {hunk.file}")
            body_lines.append(hunk.header)
            for line in hunk.lines:
                assert_no_secret(line)
                body_lines.append(line)
        return PullRequest(branch=branch, title=title, body="\n".join(body_lines))

    def dispatch_eval_workflow(
        self,
        *,
        repo: str,
        workflow: str,
        ref: str,
        inputs: Mapping[str, str],
        post: WorkflowDispatcher,
    ) -> None:
        """Start the eval workflow in ``repo``, within a bounded envelope.

        Args:
            repo: ``owner/name`` of the customer's repository.
            workflow: must be :data:`EVAL_WORKFLOW_FILE`; nothing else is dispatchable.
            ref: must be the repository's default branch.
            inputs: keys limited to :data:`DISPATCH_INPUTS`.
            post: the HTTP seam, injected rather than imported (as in
                ``reconciliation.provider_api``) so this stays dependency-free.

        Raises:
            GithubDispatchError: the workflow, ref or inputs fall outside the envelope.
        """
        if workflow != EVAL_WORKFLOW_FILE:
            raise GithubDispatchError(
                f"only {EVAL_WORKFLOW_FILE} may be dispatched, not {workflow!r}"
            )
        if ref != self._default_branch:
            raise GithubDispatchError(
                f"dispatch is limited to the default branch {self._default_branch!r}, not {ref!r}"
            )
        unexpected = sorted(set(inputs) - DISPATCH_INPUTS)
        if unexpected:
            raise GithubDispatchError(
                f"unexpected dispatch inputs {unexpected}; allowed: {sorted(DISPATCH_INPUTS)}"
            )
        post(
            f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches",
            {"ref": ref, "inputs": dict(inputs)},
        )


__all__ = [
    "ALLOWED_SCOPES",
    "DISPATCH_INPUTS",
    "EVAL_WORKFLOW_FILE",
    "ReadOnlyGithubApp",
]
