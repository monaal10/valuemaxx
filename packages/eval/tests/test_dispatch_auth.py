"""Who is allowed to claim a gateway token for an eval run."""

from __future__ import annotations

import pytest
from valuemaxx.eval.dispatch_auth import EvalDispatchDeniedError, authorize_eval_dispatch

_CLAIMS = {
    "iss": "https://token.actions.githubusercontent.com",
    "aud": "valuemaxx-eval",
    "repository": "acme/app",
    "repository_id": "12345",
    "workflow_ref": "acme/app/.github/workflows/valuemaxx-eval.yml@refs/heads/main",
    "ref": "refs/heads/main",
}


def _authorize(**over: object) -> None:
    claims = {**_CLAIMS, **over}
    authorize_eval_dispatch(
        claims=claims,
        expected_repository_id="12345",
        expected_default_branch="main",
    )


def test_a_run_of_our_workflow_on_the_default_branch_is_allowed() -> None:
    _authorize()


def test_another_repository_cannot_claim_this_tenant_s_token() -> None:
    """repository_id, not repository: a name can be freed and re-registered."""
    with pytest.raises(EvalDispatchDeniedError, match="repository"):
        _authorize(repository_id="99999")


def test_another_workflow_in_the_same_repo_cannot_claim_the_token() -> None:
    """Otherwise any workflow a contributor adds can mint a gateway token."""
    with pytest.raises(EvalDispatchDeniedError, match="workflow"):
        _authorize(
            workflow_ref="acme/app/.github/workflows/deploy.yml@refs/heads/main",
        )


def test_a_run_from_a_branch_cannot_claim_the_token() -> None:
    """A fork PR or any pushed branch would otherwise mint a token on our account."""
    with pytest.raises(EvalDispatchDeniedError, match="branch"):
        _authorize(
            ref="refs/heads/attacker",
            workflow_ref="acme/app/.github/workflows/valuemaxx-eval.yml@refs/heads/attacker",
        )


def test_a_token_from_somewhere_other_than_github_actions_is_refused() -> None:
    with pytest.raises(EvalDispatchDeniedError, match="issuer"):
        _authorize(iss="https://evil.example.com")


def test_a_token_minted_for_another_audience_is_refused() -> None:
    """An OIDC token minted for a different service must not be replayable here."""
    with pytest.raises(EvalDispatchDeniedError, match="audience"):
        _authorize(aud="some-other-service")


def test_a_missing_claim_is_a_denial_not_a_default() -> None:
    """An absent claim must never read as a satisfied one."""
    for claim in ("iss", "aud", "repository_id", "workflow_ref", "ref"):
        claims = {key: value for key, value in _CLAIMS.items() if key != claim}
        with pytest.raises(EvalDispatchDeniedError):
            authorize_eval_dispatch(
                claims=claims,
                expected_repository_id="12345",
                expected_default_branch="main",
            )
