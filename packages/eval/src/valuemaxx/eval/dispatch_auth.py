"""Who may claim a gateway token for an eval run, decided from OIDC claims alone.

A job runs on the CUSTOMER's runner, so it cannot hold a long-lived valuemaxx
credential — the repository would then contain a secret that outlives any single run,
readable by anyone who can read the repo. Instead the workflow mints a GitHub OIDC
token and exchanges it here for a short-lived, experiment-scoped gateway token.

Signature verification is NOT done here. It is the caller's job and is injected, the
same way HTTP is elsewhere in this package: this module is the pure claim policy, so
the rules below can be tested exhaustively without a network or a key.

Every check is an ALLOW-list against a specific expected value, and a missing claim is
a denial rather than a default. The three that matter:

* **repository_id, never repository.** A repository name can be renamed, deleted and
  re-registered by someone else; the numeric id cannot.
* **The workflow, not just the repo.** Without this, any workflow a contributor adds
  to that repository could mint a gateway token.
* **The default branch, not any ref.** Without this, a pushed branch — or a fork's
  pull request, where GitHub will still issue a token — could mint one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from valuemaxx.core.eval.workflow import EVAL_WORKFLOW_FILENAME
from valuemaxx.eval.errors import EvalError

if TYPE_CHECKING:
    from collections.abc import Mapping

# The only issuer that mints tokens we accept.
GITHUB_OIDC_ISSUER: Final[str] = "https://token.actions.githubusercontent.com"

# The audience our workflow requests. A token minted for another service must not be
# replayable here, which is the whole reason to require a specific one.
EVAL_TOKEN_AUDIENCE: Final[str] = "valuemaxx-eval"


class EvalDispatchDeniedError(EvalError):
    """An OIDC token did not authorize a gateway token for this experiment."""


def authorize_eval_dispatch(
    *,
    claims: Mapping[str, object],
    expected_repository_id: str,
    expected_default_branch: str,
) -> None:
    """Raise unless ``claims`` authorize an eval run for this tenant's repository.

    Args:
        claims: the VERIFIED claims of a GitHub Actions OIDC token. Verifying the
            signature is the caller's responsibility; this decides policy.
        expected_repository_id: the numeric repo id recorded when the App was installed.
        expected_default_branch: that repository's default branch.

    Raises:
        EvalDispatchDeniedError: any claim is missing or does not match.
    """
    issuer = _claim(claims, "iss")
    if issuer != GITHUB_OIDC_ISSUER:
        raise EvalDispatchDeniedError(f"untrusted issuer {issuer!r}")

    audience = _claim(claims, "aud")
    if audience != EVAL_TOKEN_AUDIENCE:
        raise EvalDispatchDeniedError(f"wrong audience {audience!r}; token is not for this service")

    repository_id = _claim(claims, "repository_id")
    if repository_id != expected_repository_id:
        raise EvalDispatchDeniedError(
            f"repository {repository_id!r} is not the installed repository"
        )

    ref = _claim(claims, "ref")
    expected_ref = f"refs/heads/{expected_default_branch}"
    if ref != expected_ref:
        raise EvalDispatchDeniedError(f"branch {ref!r} is not the default branch {expected_ref!r}")

    workflow_ref = _claim(claims, "workflow_ref")
    # `workflow_ref` is "owner/repo/.github/workflows/<file>@<ref>". Both halves are
    # checked: the file, so another workflow cannot mint a token, and the ref, so the
    # same file running from a branch cannot either.
    path, _, at_ref = workflow_ref.partition("@")
    if not path.endswith(f"/.github/workflows/{EVAL_WORKFLOW_FILENAME}"):
        raise EvalDispatchDeniedError(f"workflow {path!r} may not claim an eval token")
    if at_ref != expected_ref:
        raise EvalDispatchDeniedError(f"workflow ran from branch {at_ref!r}, not {expected_ref!r}")


def _claim(claims: Mapping[str, object], name: str) -> str:
    """Return a required string claim; absence is a denial, never a default."""
    value = claims.get(name)
    if not isinstance(value, str) or not value:
        raise EvalDispatchDeniedError(f"missing or non-string claim {name!r}")
    return value
