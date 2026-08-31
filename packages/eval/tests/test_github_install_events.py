"""Turning a GitHub installation event into rows, and refusing when we cannot."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from valuemaxx.core.ids import TenantId
from valuemaxx.eval.github_install import (
    GithubInstallEventError,
    repos_from_installation_event,
)

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)


def _event(**over: object) -> str:
    body: dict[str, object] = {
        "action": "created",
        "installation": {"id": 77},
        "repositories": [
            {"id": 12345, "full_name": "acme/app"},
            {"id": 67890, "full_name": "acme/other"},
        ],
    }
    body.update(over)
    return json.dumps(body)


def test_an_installation_event_becomes_one_row_per_repository() -> None:
    repos = repos_from_installation_event(_event(), tenant_id=_TENANT, now=_NOW)
    assert [(r.repository, r.repository_id) for r in repos] == [
        ("acme/app", "12345"),
        ("acme/other", "67890"),
    ]
    assert all(r.installation_id == "77" for r in repos)


def test_the_default_branch_is_left_unknown_because_github_does_not_send_it() -> None:
    """Recording a guessed 'main' here would be indistinguishable from a real answer."""
    (first, _) = repos_from_installation_event(_event(), tenant_id=_TENANT, now=_NOW)
    assert first.default_branch is None


def test_repositories_added_later_are_read_from_their_own_field() -> None:
    """`installation_repositories` reports additions separately from the install."""
    body = {
        "action": "added",
        "installation": {"id": 77},
        "repositories_added": [{"id": 999, "full_name": "acme/late"}],
    }
    repos = repos_from_installation_event(json.dumps(body), tenant_id=_TENANT, now=_NOW)
    assert [r.repository for r in repos] == ["acme/late"]


def test_an_event_with_no_installation_id_is_refused() -> None:
    """Without it nothing can be dispatched later, so the row would be inert."""
    with pytest.raises(GithubInstallEventError, match="installation"):
        repos_from_installation_event(_event(installation={}), tenant_id=_TENANT, now=_NOW)


def test_a_repository_missing_its_id_is_skipped_not_guessed() -> None:
    """The numeric id is the whole point of recording this; a row without one is inert."""
    body = json.loads(_event())
    body["repositories"][0].pop("id")
    repos = repos_from_installation_event(json.dumps(body), tenant_id=_TENANT, now=_NOW)
    assert [r.repository for r in repos] == ["acme/other"]


def test_a_malformed_body_is_refused_rather_than_parsed_partially() -> None:
    for bad in ("", "{", "[]", '{"installation": 5}'):
        with pytest.raises(GithubInstallEventError):
            repos_from_installation_event(bad, tenant_id=_TENANT, now=_NOW)
