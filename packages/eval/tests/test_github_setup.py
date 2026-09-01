"""Proving the person linking an installation actually owns it."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from valuemaxx.core.ids import TenantId
from valuemaxx.eval.github_setup import (
    GithubInstallNotOwnedError,
    assert_installation_owned,
    repos_from_user_installation,
)

_TENANT = TenantId(uuid4())
_NOW = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)


def _installations(*ids: int) -> str:
    return json.dumps({"total_count": len(ids), "installations": [{"id": i} for i in ids]})


def test_an_installation_the_user_can_see_is_accepted() -> None:
    assert_installation_owned(_installations(77, 88), "77")


def test_someone_elses_installation_is_refused() -> None:
    """The whole reason this route needs user-to-server auth.

    `installation_id` arrives in a query string and is not authenticated. Without this
    check, anyone signed into their own workspace could link it to another company's
    repositories and then dispatch jobs into repos they do not own.
    """
    with pytest.raises(GithubInstallNotOwnedError, match="not one of"):
        assert_installation_owned(_installations(88, 99), "77")


def test_a_user_with_no_installations_is_refused() -> None:
    with pytest.raises(GithubInstallNotOwnedError):
        assert_installation_owned(_installations(), "77")


def test_a_malformed_installations_payload_is_refused_not_trusted() -> None:
    """An unreadable answer from GitHub must never read as 'yes, they own it'."""
    for bad in ("", "{", "[]", '{"installations": 5}', '{"installations": [{"id": null}]}'):
        with pytest.raises(GithubInstallNotOwnedError):
            assert_installation_owned(bad, "77")


def test_installation_ids_are_compared_as_strings_not_numbers() -> None:
    """GitHub sends the id as JSON number and the query string as text."""
    assert_installation_owned(_installations(77), "77")
    with pytest.raises(GithubInstallNotOwnedError):
        assert_installation_owned(_installations(770), "77")


def _repos_payload() -> str:
    return json.dumps(
        {
            "total_count": 2,
            "repositories": [
                {"id": 12345, "full_name": "acme/app", "default_branch": "trunk"},
                {"id": 67890, "full_name": "acme/other", "default_branch": "main"},
            ],
        }
    )


def test_the_repositories_endpoint_supplies_the_default_branch_the_webhook_cannot() -> None:
    """Unlike the installation webhook, this payload carries full repository objects."""
    repos = repos_from_user_installation(
        _repos_payload(), tenant_id=_TENANT, installation_id="77", now=_NOW
    )
    assert [(r.repository, r.repository_id, r.default_branch) for r in repos] == [
        ("acme/app", "12345", "trunk"),
        ("acme/other", "67890", "main"),
    ]


def test_a_repository_without_a_numeric_id_is_skipped() -> None:
    payload = json.loads(_repos_payload())
    payload["repositories"][0].pop("id")
    repos = repos_from_user_installation(
        json.dumps(payload), tenant_id=_TENANT, installation_id="77", now=_NOW
    )
    assert [r.repository for r in repos] == ["acme/other"]
