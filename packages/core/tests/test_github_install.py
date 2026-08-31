"""What a GitHub App installation records, and why the numeric id is the point."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError
from valuemaxx.core.eval import GithubInstalledRepo
from valuemaxx.core.ids import TenantId

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)


def _repo(**over: object) -> GithubInstalledRepo:
    kwargs: dict[str, object] = {
        "tenant_id": _TENANT,
        "repository": "acme/app",
        "repository_id": "12345",
        "default_branch": "main",
        "installation_id": "77",
        "installed_at": _NOW,
    }
    kwargs.update(over)
    return GithubInstalledRepo(**kwargs)  # type: ignore[arg-type]


def test_an_installation_records_the_numeric_id_a_human_cannot_know() -> None:
    """This is the whole reason the install step exists.

    An operator confirming an eval suite knows `acme/app`. They do not know 12345, and
    the OIDC check compares 12345 — because a repository NAME can be renamed, freed and
    re-registered by somebody else while the id cannot.
    """
    installed = _repo()
    assert installed.repository_id == "12345"
    assert installed.repository == "acme/app"


def test_a_repository_must_be_owner_slash_name() -> None:
    with pytest.raises(ValidationError):
        _repo(repository="app")


def test_the_default_branch_may_be_absent_because_github_does_not_send_it() -> None:
    """The installation payload carries id and full_name; it does not carry this.

    Unlike a numeric id, an operator knows their own default branch, so the confirm asks
    for it rather than this pretending to know.
    """
    assert _repo(default_branch=None).default_branch is None
    assert _repo(default_branch="trunk").default_branch == "trunk"


def test_an_installation_id_is_required() -> None:
    """Without it we cannot mint a token to dispatch with, so the row is useless."""
    with pytest.raises(ValidationError):
        _repo(installation_id="")
