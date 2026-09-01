"""Proving that whoever is linking a GitHub installation actually owns it.

The Setup URL GitHub redirects to after an install carries ``?installation_id=…``, and
that number is **not authenticated**. Nothing stops someone signed into their own
workspace from visiting the setup route with an installation id belonging to another
company: their workspace would then be linked to that company's repositories, and since
a linked installation is exactly what confirming a suite and dispatching a job trust,
they could start workflows in repositories they do not own.

So the id is checked against what the INSTALLING USER can actually see, using a
user-to-server token exchanged from the ``code`` GitHub sends alongside it. Everything
here is pure: the token exchange and the two API reads are injected by the caller, so
the rule that matters is testable without a network.

Two properties this keeps:

* **An unreadable answer is a refusal.** A malformed or unexpected payload from GitHub
  must never read as "yes, they own it" — the failure mode of a silent yes is somebody
  else's repositories attached to your workspace.
* **Ids are compared as strings.** GitHub sends the id as a JSON number and the query
  string as text, and ``770`` must not satisfy a check for ``77``.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from valuemaxx.core.eval import GithubInstalledRepo
from valuemaxx.eval.errors import EvalError

if TYPE_CHECKING:
    from datetime import datetime

    from valuemaxx.core.ids import TenantId


class GithubInstallNotOwnedError(EvalError):
    """The installation being linked is not one the authenticated user can see."""


def assert_installation_owned(installations: str, installation_id: str) -> None:
    """Raise unless ``installation_id`` appears in the user's own installation list.

    Args:
        installations: the body of ``GET /user/installations``, fetched with a
            user-to-server token belonging to the person doing the linking.
        installation_id: the id from the setup redirect's query string.

    Raises:
        GithubInstallNotOwnedError: the payload is unreadable, or the id is not theirs.
    """
    try:
        payload: object = json.loads(installations) if installations.strip() else None
    except json.JSONDecodeError as exc:
        raise GithubInstallNotOwnedError(f"could not read the user's installations: {exc}") from exc
    if not isinstance(payload, dict):
        raise GithubInstallNotOwnedError("the user's installations were not a JSON object")

    listed = cast("dict[str, object]", payload).get("installations")
    if not isinstance(listed, list):
        raise GithubInstallNotOwnedError("the user's installations were not a list")

    owned: set[str] = set()
    for entry in cast("list[object]", listed):
        if not isinstance(entry, dict):
            continue
        identifier = cast("dict[str, object]", entry).get("id")
        if identifier is None or isinstance(identifier, bool):
            continue
        owned.add(str(identifier))

    if installation_id not in owned:
        raise GithubInstallNotOwnedError(
            f"installation {installation_id!r} is not one of this user's installations"
        )


def repos_from_user_installation(
    repositories: str, *, tenant_id: TenantId, installation_id: str, now: datetime
) -> tuple[GithubInstalledRepo, ...]:
    """Read ``GET /user/installations/{id}/repositories`` into rows.

    Unlike the installation WEBHOOK, this endpoint returns full repository objects, so
    the default branch is known here and does not have to be asked for.
    """
    try:
        payload: object = json.loads(repositories) if repositories.strip() else None
    except json.JSONDecodeError as exc:
        raise GithubInstallNotOwnedError(f"could not read the repositories: {exc}") from exc
    if not isinstance(payload, dict):
        return ()
    listed = cast("dict[str, object]", payload).get("repositories")
    if not isinstance(listed, list):
        return ()

    rows: list[GithubInstalledRepo] = []
    for entry in cast("list[object]", listed):
        if not isinstance(entry, dict):
            continue
        repo = cast("dict[str, object]", entry)
        full_name, repo_id = repo.get("full_name"), repo.get("id")
        branch = repo.get("default_branch")
        if not isinstance(full_name, str) or "/" not in full_name:
            continue
        # The numeric id is the entire reason for this row; one without it is inert.
        if repo_id is None or isinstance(repo_id, bool):
            continue
        rows.append(
            GithubInstalledRepo(
                tenant_id=tenant_id,
                repository=full_name,
                repository_id=str(repo_id),
                default_branch=branch if isinstance(branch, str) and branch else None,
                installation_id=installation_id,
                installed_at=now,
            )
        )
    return tuple(rows)


__all__ = [
    "GithubInstallNotOwnedError",
    "assert_installation_owned",
    "repos_from_user_installation",
]
