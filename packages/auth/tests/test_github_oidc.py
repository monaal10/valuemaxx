"""Verifying a GitHub Actions OIDC token before any claim in it is believed."""

from __future__ import annotations

import base64
import json
import time
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from valuemaxx.auth.github_oidc import GithubOidcInvalidError, verify_github_oidc

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _jwks(key: rsa.RSAPrivateKey = _KEY, kid: str = "k1") -> dict[str, Any]:
    numbers = key.public_key().public_numbers()
    return {
        "keys": [
            {
                "kty": "RSA",
                "kid": kid,
                "alg": "RS256",
                "n": _b64(numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")),
                "e": _b64(numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big")),
            }
        ]
    }


def _token(
    *,
    key: rsa.RSAPrivateKey = _KEY,
    header: dict[str, Any] | None = None,
    claims: dict[str, Any] | None = None,
    signature: bytes | None = None,
) -> str:
    head = {"alg": "RS256", "typ": "JWT", "kid": "k1", **(header or {})}
    body = {
        "iss": "https://token.actions.githubusercontent.com",
        "aud": "valuemaxx-eval",
        "exp": int(time.time()) + 300,
        "iat": int(time.time()) - 10,
        "repository_id": "12345",
        **(claims or {}),
    }
    signing_input = f"{_b64(json.dumps(head).encode())}.{_b64(json.dumps(body).encode())}"
    sig = (
        signature
        if signature is not None
        else key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    )
    return f"{signing_input}.{_b64(sig)}"


def _verify(token: str, jwks: dict[str, Any] | None = None) -> dict[str, object]:
    return verify_github_oidc(token, jwks=jwks if jwks is not None else _jwks(), now=time.time())


def test_a_genuinely_signed_token_yields_its_claims() -> None:
    assert _verify(_token())["repository_id"] == "12345"


def test_a_token_signed_by_another_key_is_refused() -> None:
    """The whole point. Anyone can write claims; only GitHub can sign them."""
    with pytest.raises(GithubOidcInvalidError, match="signature"):
        _verify(_token(key=_OTHER_KEY))


def test_a_tampered_payload_is_refused() -> None:
    head, _body, sig = _token().split(".")
    forged = json.dumps({"repository_id": "99999", "aud": "valuemaxx-eval"}).encode()
    with pytest.raises(GithubOidcInvalidError, match="signature"):
        _verify(f"{head}.{_b64(forged)}.{sig}")


def test_the_alg_none_attack_is_refused() -> None:
    """`alg: none` with an empty signature is the oldest JWT bypass there is."""
    with pytest.raises(GithubOidcInvalidError, match="algorithm"):
        _verify(_token(header={"alg": "none"}, signature=b""))


def test_a_symmetric_algorithm_is_refused() -> None:
    """HS256 signed with the PUBLIC key is the algorithm-confusion attack."""
    with pytest.raises(GithubOidcInvalidError, match="algorithm"):
        _verify(_token(header={"alg": "HS256"}))


def test_a_key_id_that_is_not_in_the_jwks_is_refused() -> None:
    """Never fall back to 'try every key' - that is how a rotated-out key gets reused."""
    with pytest.raises(GithubOidcInvalidError, match="key"):
        _verify(_token(header={"kid": "unknown"}))


def test_a_token_with_no_key_id_is_refused() -> None:
    with pytest.raises(GithubOidcInvalidError, match="key"):
        _verify(_token(header={"kid": None}))


def test_an_expired_token_is_refused() -> None:
    with pytest.raises(GithubOidcInvalidError, match="expired"):
        _verify(_token(claims={"exp": int(time.time()) - 3600}))


def test_a_small_clock_difference_does_not_reject_a_live_token() -> None:
    """Their issuer's clock and ours are not the same clock.

    The allowance is bounded and deliberate: without it, a token GitHub considers valid
    is rejected here and the job fails for a reason nobody can see.
    """
    assert _verify(_token(claims={"exp": int(time.time()) - 5}))["repository_id"] == "12345"


def test_a_token_with_no_expiry_is_refused() -> None:
    """A missing exp must not read as 'never expires'."""
    _head, body, _sig = _token().split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=="))
    del claims["exp"]
    with pytest.raises(GithubOidcInvalidError, match="expir"):
        _verify(_token(claims={**claims, "exp": None}))


def test_structurally_broken_input_is_refused_not_crashed_on() -> None:
    for bad in ("", "not-a-jwt", "a.b", "a.b.c.d", "!!!.???.***"):
        with pytest.raises(GithubOidcInvalidError):
            _verify(bad)
