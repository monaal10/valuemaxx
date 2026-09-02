"""Resolving the caller into a :class:`Principal` — ingest key first, then session.

Two kinds of caller reach these routes. The gateway and the SDKs present an ingest
key in ``X-API-Key``; a human in the console presents a session cookie issued by the
identity provider. Both must resolve to exactly one tenant, and that tenant then
overrides anything the request body claimed (see ``valuemaxx.api.projection``).

The order is deliberate. An explicit key beats a cookie, because a browser can carry
a stale session into a request that also bears a valid key, and preferring the cookie
would silently run that call as the wrong principal. An unknown key is not fatal on
its own — it falls through to the session — but exhausting both is a 401.

Everything here fails closed. A key mapped to something that is not a tenant UUID is
a misconfiguration, and a misconfiguration must refuse rather than invent a tenant.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from valuemaxx.api.errors import AuthError
from valuemaxx.core.ids import TenantId
from valuemaxx.domain.auth import Principal, PrincipalKind

if TYPE_CHECKING:
    from valuemaxx.auth.port import IngestKeyDirectory, SessionVerifier

SESSION_COOKIE = "__Secure-neon-auth.session_token"
"""The cookie Neon's Better Auth sets over HTTPS.

Read off a real sign-up response, not from documentation. Better Auth prefixes the
cookie with the project name and adds ``__Secure-`` when the response is HTTPS, so
this is the production spelling."""

SESSION_COOKIE_INSECURE = "neon-auth.session_token"
"""The same cookie without the ``__Secure-`` prefix, which Better Auth drops off
HTTPS. Both must be accepted or authentication works in exactly one of local
development and production, and the failure looks identical either way: every
signed-in request 401s and nothing says why."""


def session_token_from_cookie(value: str | None) -> str | None:
    """Extract the session token from a cookie value.

    The cookie is ``<token>.<signature>``; the ``session`` table stores only the
    token, so passing the whole value looks up a row that cannot exist. An unsigned
    value (Better Auth omits the signature when no secret is set) is the token
    itself and is returned unchanged.
    """
    if value is None:
        return None
    token = value.strip().split(".", 1)[0]
    return token or None


class PrincipalResolver:
    """Resolves an ingest key or a session token to exactly one principal."""

    def __init__(
        self,
        *,
        api_keys: dict[str, str],
        session_verifier: SessionVerifier,
        directory: IngestKeyDirectory | None = None,
    ) -> None:
        # Copy so a later mutation of the caller's dict cannot change resolution.
        self._api_keys: dict[str, str] = dict(api_keys)
        self._session_verifier = session_verifier
        self._directory = directory

    async def resolve(self, *, api_key: str | None, session_token: str | None) -> Principal:
        """Return the principal for this request, or raise :class:`AuthError`.

        Raises:
            AuthError: neither credential resolved. The app maps this to HTTP 401.
        """
        from_key = self._from_api_key(api_key)
        if from_key is not None:
            return from_key

        issued = await self._from_issued_key(api_key)
        if issued is not None:
            return Principal(
                tenant_id=issued,
                subject=_key_subject(api_key or ""),
                kind=PrincipalKind.INGEST_KEY,
            )

        if session_token:
            principal = await self._session_verifier.verify(session_token)
            if principal is not None:
                return principal

        raise AuthError("no valid API key or session")

    async def resolve_tenant(self, *, api_key: str | None, session_token: str | None) -> str:
        """Return just the tenant scope for the body override.

        The projection needs a tenant string, not a full principal, and the ingest
        key map is not required to hold UUIDs — deployments configure it as free
        text and the existing fixtures rely on that. So this path stays lenient
        where :meth:`resolve` is strict: it returns whatever the key maps to.

        A session, by contrast, always yields a real ``TenantId``, because it came
        through :class:`~valuemaxx.domain.auth.Principal` to get here.

        Once ingest keys are issued rather than configured (and are therefore always
        UUID-mapped), this should collapse into ``resolve`` and stop being lenient.

        Raises:
            AuthError: neither credential resolved.
        """
        if api_key:
            mapped = self._api_keys.get(api_key)
            if mapped is not None:
                return mapped

        issued = await self._from_issued_key(api_key)
        if issued is not None:
            return str(issued)

        if session_token:
            principal = await self._session_verifier.verify(session_token)
            if principal is not None:
                return str(principal.tenant_id)

        raise AuthError("no valid API key or session")

    async def _from_issued_key(self, api_key: str | None) -> TenantId | None:
        """Resolve a key minted in the console, or ``None`` to let the session try.

        Only reached when the configured map missed, so a self-hosted deployment
        with environment keys never pays a round trip on a captured span.
        """
        if not api_key or self._directory is None:
            return None
        try:
            return await self._directory.tenant_for(api_key)
        except Exception as exc:
            raise _directory_unavailable() from exc

    def _from_api_key(self, api_key: str | None) -> Principal | None:
        """Resolve an ingest key, or ``None`` to let the session have a turn."""
        if not api_key:
            return None
        tenant_raw = self._api_keys.get(api_key)
        if tenant_raw is None:
            return None

        try:
            tenant = UUID(tenant_raw)
        except ValueError as exc:
            # The key matched but its tenant is not a UUID. This is our own
            # configuration being wrong, and the only safe response is to refuse:
            # continuing would either crash deeper in or, worse, coerce the value
            # into some other tenant's id.
            raise AuthError(f"api key maps to an invalid tenant: {tenant_raw!r}") from exc

        return Principal(
            tenant_id=TenantId(tenant),
            subject=_key_subject(api_key),
            kind=PrincipalKind.INGEST_KEY,
        )


def _directory_unavailable() -> AuthError:
    """The error raised when the key directory cannot answer.

    Deliberately NOT a fall-through to the session. A key that would resolve to
    tenant A, presented alongside a stale cookie for tenant B, would then run as B —
    exactly the wrong-principal hazard the key-first ordering exists to prevent.
    """
    return AuthError("ingest key directory unavailable")


def _key_subject(api_key: str) -> str:
    """A stable, non-secret handle for the key that authenticated this call.

    The key itself must never become the subject: subjects end up in logs and audit
    trails, and a credential in a log is a credential leaked. The last four
    characters are enough to tell two of a tenant's keys apart when revoking one.
    """
    return f"key_{api_key[-4:]}" if len(api_key) >= 4 else "key_????"


__all__ = [
    "SESSION_COOKIE",
    "SESSION_COOKIE_INSECURE",
    "PrincipalResolver",
    "session_token_from_cookie",
]
