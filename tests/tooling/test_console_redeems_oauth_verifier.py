"""The console must redeem an OAuth verifier before it asks who is signed in.

Neon Auth's social flow returns to the callback URL with a one-time verifier in the
query string and NO session cookie. The session exists only after that verifier is
presented to ``get-session`` on our own origin.

The failure is silent and looks like success: the provider authorises, the browser
lands back on the console, ``get-session`` says anonymous, and the user is shown the
sign-in page again with nothing logged anywhere. There is no test runner in
``web/console``, so this pins the wiring from here rather than not at all.
"""

from __future__ import annotations

from pathlib import Path

CONSOLE = Path(__file__).resolve().parents[2] / "web" / "console" / "src"
PARAM = "neon_auth_session_verifier"


def test_the_client_knows_the_verifier_parameter() -> None:
    auth = (CONSOLE / "lib" / "auth.ts").read_text(encoding="utf-8")

    assert PARAM in auth, "nothing reads the OAuth verifier, so social sign-in cannot work"
    assert "completeSocialSignIn" in auth


def test_the_verifier_is_sent_to_get_session() -> None:
    """Presenting it to get-session is what mints the first-party cookie."""
    auth = (CONSOLE / "lib" / "auth.ts").read_text(encoding="utf-8")
    redeem = auth[auth.index("completeSocialSignIn") :]

    assert "/get-session?" in redeem


def test_the_spent_verifier_is_cleared_from_the_url() -> None:
    """It is single-use: left in place, a refresh replays a spent token and reads
    to the user as a broken account."""
    auth = (CONSOLE / "lib" / "auth.ts").read_text(encoding="utf-8")
    redeem = auth[auth.index("completeSocialSignIn") :]

    assert "delete" in redeem
    assert "replaceState" in redeem


def test_the_app_redeems_before_reading_the_session() -> None:
    """Order is the whole fix. Reading the session first always says anonymous."""
    app = (CONSOLE / "App.tsx").read_text(encoding="utf-8")

    assert "completeSocialSignIn" in app, "App never redeems the verifier"
    assert app.index("completeSocialSignIn(") < app.index("await getSession()")
