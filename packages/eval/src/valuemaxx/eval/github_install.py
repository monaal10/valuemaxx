"""Read a GitHub App installation event into the rows a confirm resolves against.

The event tells us the one thing an operator cannot know: each repository's NUMERIC id.
The OIDC check compares that id because a repository NAME can be renamed, freed and
re-registered by somebody else, and the id cannot.

It does NOT tell us the default branch — GitHub's installation payload carries ``id``
and ``full_name`` and nothing else useful. That is left ``None`` rather than filled with
a plausible ``main``, because a guess recorded here is indistinguishable from a real
answer later. The confirm asks the operator instead, which is reasonable: unlike a
numeric id, people know their own default branch.

Parsing only. Signature verification belongs to the surface that received the bytes,
and happens before this is called.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from valuemaxx.core.eval import GithubInstalledRepo
from valuemaxx.eval.errors import EvalError

if TYPE_CHECKING:
    from datetime import datetime

    from valuemaxx.core.ids import TenantId


class GithubInstallEventError(EvalError):
    """An installation event could not be read into repository rows."""


def repos_from_installation_event(
    raw: str, *, tenant_id: TenantId, now: datetime
) -> tuple[GithubInstalledRepo, ...]:
    """Return one row per repository the event names.

    Reads both shapes GitHub sends: ``installation`` carries ``repositories``, while
    ``installation_repositories`` carries ``repositories_added`` — the same fact under
    two names, and missing one would silently ignore every repository added after the
    initial install.

    Args:
        raw: the verified request body.
        tenant_id: the tenant this installation belongs to, established by the caller.
        now: when this was recorded.

    Raises:
        GithubInstallEventError: the body is malformed or names no installation.
    """
    payload = _object(raw)
    installation = payload.get("installation")
    if not isinstance(installation, dict):
        raise GithubInstallEventError("event carries no installation object")
    installation_id = cast("dict[str, object]", installation).get("id")
    if installation_id is None or isinstance(installation_id, bool):
        raise GithubInstallEventError("event carries no installation id")

    listed = payload.get("repositories")
    if not isinstance(listed, list):
        listed = payload.get("repositories_added")
    if not isinstance(listed, list):
        return ()

    rows: list[GithubInstalledRepo] = []
    for entry in cast("list[object]", listed):
        if not isinstance(entry, dict):
            continue
        repo = cast("dict[str, object]", entry)
        full_name, repo_id = repo.get("full_name"), repo.get("id")
        # A repository without its numeric id is skipped rather than stored: the id is
        # the entire reason for this row, and one without it could never be matched.
        if not isinstance(full_name, str) or "/" not in full_name:
            continue
        if repo_id is None or isinstance(repo_id, bool):
            continue
        rows.append(
            GithubInstalledRepo(
                tenant_id=tenant_id,
                repository=full_name,
                repository_id=str(repo_id),
                default_branch=None,
                installation_id=str(installation_id),
                installed_at=now,
            )
        )
    return tuple(rows)


def _object(raw: str) -> dict[str, object]:
    try:
        payload: object = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise GithubInstallEventError(f"installation event is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise GithubInstallEventError("installation event must be a JSON object")
    return cast("dict[str, object]", payload)


__all__ = ["GithubInstallEventError", "repos_from_installation_event"]
