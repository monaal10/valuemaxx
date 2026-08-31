"""Verify a GitHub Actions OIDC token, before any claim inside it is believed.

A customer's CI proves who it is with a short-lived OIDC token rather than a
long-lived valuemaxx credential — a repository holding a credential that outlives one
run is a secret anyone with read access can take. Everything downstream of this module
trusts the claims it returns, so verification happens first and completely.

The rules here are the ones JWT implementations classically get wrong, and each has a
test that attacks it:

* **The algorithm comes from us, not from the token.** ``alg: none`` with an empty
  signature is the oldest bypass there is, and ``HS256`` signed with the public key is
  algorithm confusion. Only RS256 is accepted, whatever the header claims.
* **The key is chosen by ``kid``, with no fallback.** "Try every key in the set" is how
  a key rotated out for cause gets to sign one more token.
* **A missing claim is never a satisfied one.** No ``exp`` means refused, not
  "never expires".
* **The signature is checked before any claim is read for a decision.** The payload of
  an unverified token is attacker-controlled text.

JWKS fetching is the caller's job and is injected as plain data, so this stays pure and
every rule above is tested without a network.
"""

from __future__ import annotations

import base64
import binascii
import json
from typing import TYPE_CHECKING, Final, cast

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from valuemaxx.core import AtmError

if TYPE_CHECKING:
    from collections.abc import Mapping

# The only signature algorithm GitHub uses, and the only one we will verify.
_ALGORITHM: Final[str] = "RS256"

# Tokens are minted for a single job and GitHub issues them with a short life. A small
# allowance absorbs clock skew between their issuer and us without meaningfully
# extending the window.
_CLOCK_SKEW_SECONDS: Final[int] = 60


class GithubOidcInvalidError(AtmError):
    """An OIDC token could not be verified, so none of its claims may be used."""


def verify_github_oidc(token: str, *, jwks: Mapping[str, object], now: float) -> dict[str, object]:
    """Verify ``token`` against ``jwks`` and return its claims.

    Args:
        token: the compact JWS the workflow presented.
        jwks: GitHub's published key set, fetched by the caller.
        now: current epoch seconds, injected so expiry is testable.

    Returns:
        The verified claims. Authorization decisions are made elsewhere, from these.

    Raises:
        GithubOidcInvalidError: the token is malformed, signed with the wrong key or
            algorithm, references an unknown key, or has expired.
    """
    header_b64, payload_b64, signature_b64 = _split(token)
    header = _decode_json(header_b64, "header")

    # The algorithm is OURS, not the token's. A token that names another algorithm is
    # refused rather than verified differently.
    if header.get("alg") != _ALGORITHM:
        raise GithubOidcInvalidError(
            f"unsupported algorithm {header.get('alg')!r}; only {_ALGORITHM} is accepted"
        )
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise GithubOidcInvalidError("token names no signing key (kid)")

    public_key = _public_key(jwks, kid)
    signing_input = f"{header_b64}.{payload_b64}".encode()
    try:
        public_key.verify(
            _b64decode(signature_b64), signing_input, padding.PKCS1v15(), hashes.SHA256()
        )
    except (InvalidSignature, ValueError) as exc:
        raise GithubOidcInvalidError("token signature is not valid") from exc

    claims = _decode_json(payload_b64, "payload")
    _require_unexpired(claims, now)
    return claims


def _public_key(jwks: Mapping[str, object], kid: str) -> rsa.RSAPublicKey:
    """Find the one key named by ``kid``. There is deliberately no fallback."""
    keys = jwks.get("keys")
    if not isinstance(keys, list):
        raise GithubOidcInvalidError("key set has no `keys` array")
    for entry in cast("list[object]", keys):
        if not isinstance(entry, dict):
            continue
        jwk = cast("dict[str, object]", entry)
        if jwk.get("kid") != kid:
            continue
        modulus, exponent = jwk.get("n"), jwk.get("e")
        if not isinstance(modulus, str) or not isinstance(exponent, str):
            raise GithubOidcInvalidError(f"signing key {kid!r} is not a usable RSA key")
        numbers = rsa.RSAPublicNumbers(
            e=int.from_bytes(_b64decode(exponent), "big"),
            n=int.from_bytes(_b64decode(modulus), "big"),
        )
        return numbers.public_key()
    raise GithubOidcInvalidError(f"no signing key {kid!r} in the key set")


def _require_unexpired(claims: Mapping[str, object], now: float) -> None:
    expiry = claims.get("exp")
    if not isinstance(expiry, (int, float)) or isinstance(expiry, bool):
        raise GithubOidcInvalidError("token has no expiry; a missing exp is not 'never expires'")
    if float(expiry) + _CLOCK_SKEW_SECONDS < now:
        raise GithubOidcInvalidError("token has expired")


def _split(token: str) -> tuple[str, str, str]:
    parts = token.split(".")
    if len(parts) != 3 or not all(parts[:2]):
        raise GithubOidcInvalidError("token is not a compact JWS")
    return parts[0], parts[1], parts[2]


def _decode_json(segment: str, what: str) -> dict[str, object]:
    try:
        parsed: object = json.loads(_b64decode(segment))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise GithubOidcInvalidError(f"token {what} is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise GithubOidcInvalidError(f"token {what} is not an object")
    return cast("dict[str, object]", parsed)


def _b64decode(segment: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))
    except (binascii.Error, ValueError) as exc:
        raise GithubOidcInvalidError("token is not valid base64url") from exc


__all__ = ["GithubOidcInvalidError", "verify_github_oidc"]
