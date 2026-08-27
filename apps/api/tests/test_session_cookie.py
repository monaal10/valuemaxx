"""Reading the session cookie Neon actually sets.

Every value here was read off a real sign-up response, not from documentation:

    __Secure-neon-auth.session_token=iOqgkNcTblksh….0bkxBptVFfxnn8%2Bi…;
        Max-Age=604800; Path=/; HttpOnly; Secure; SameSite=None; Partitioned

Two things follow, and both were wrong before:

* the cookie is **not** called ``better-auth.session_token``. Better Auth prefixes
  it with the project name, and adds ``__Secure-`` when the response is HTTPS —
  which means the name differs between local development and production, so both
  spellings have to work;
* the value is ``<token>.<signature>``. The ``session`` table stores only the
  token, so passing the whole cookie value looks up a row that cannot exist.

Either mistake produces exactly one symptom — every signed-in request 401s — and
nothing in the logs says which.
"""

from __future__ import annotations

from valuemaxx.api.principal import (
    SESSION_COOKIE,
    SESSION_COOKIE_INSECURE,
    session_token_from_cookie,
)

# Captured verbatim from a real Neon Auth sign-up.
_REAL = "iOqgkNcTblkshtQeRwQcOOEYEoHcj7Eo.0bkxBptVFfxnn8%2BiWWjZQcOLUgqXc%2FuE0X30SPWdYZI%3D"
_TOKEN = "iOqgkNcTblkshtQeRwQcOOEYEoHcj7Eo"


def test_the_signature_is_stripped_from_a_real_cookie() -> None:
    assert session_token_from_cookie(_REAL) == _TOKEN


def test_an_unsigned_value_is_used_as_is() -> None:
    """Better Auth omits the signature when no secret is configured; the token is
    then the whole value and must not be truncated to nothing."""
    assert session_token_from_cookie(_TOKEN) == _TOKEN


def test_nothing_is_nothing() -> None:
    assert session_token_from_cookie(None) is None
    assert session_token_from_cookie("") is None
    assert session_token_from_cookie("   ") is None


def test_a_leading_dot_yields_no_token_rather_than_an_empty_one() -> None:
    """An empty token would be looked up in the session table, where an empty
    string could in principle match a corrupt row. Refuse before the query."""
    assert session_token_from_cookie(".signature") is None


def test_both_cookie_names_are_known() -> None:
    """The __Secure- prefix is added on HTTPS and dropped otherwise, so the name
    differs between local development and production. Supporting only one means
    auth works in exactly one of the two environments."""
    assert SESSION_COOKIE == "__Secure-neon-auth.session_token"
    assert SESSION_COOKIE_INSECURE == "neon-auth.session_token"
