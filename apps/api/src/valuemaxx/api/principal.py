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
from valuemaxx.core.auth import Principal, PrincipalKind
from valuemaxx.core.ids import TenantId

if TYPE_CHECKING:
    from valuemaxx.auth.port import SessionVerifier


class PrincipalResolver:
    """Resolves an ingest key or a session token to exactly one principal."""

    def __init__(
        self,
        *,
        api_keys: dict[str, str],
        session_verifier: SessionVerifier,
    ) -> None:
        # Copy so a later mutation of the caller's dict cannot change resolution.
        self._api_keys: dict[str, str] = dict(api_keys)
        self._session_verifier = session_verifier

    async def resolve(self, *, api_key: str | None, session_token: str | None) -> Principal:
        """Return the principal for this request, or raise :class:`AuthError`.

        Raises:
            AuthError: neither credential resolved. The app maps this to HTTP 401.
        """
        from_key = self._from_api_key(api_key)
        if from_key is not None:
            return from_key

        if session_token:
            principal = await self._session_verifier.verify(session_token)
            if principal is not None:
                return principal

        raise AuthError("no valid API key or session")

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


def _key_subject(api_key: str) -> str:
    """A stable, non-secret handle for the key that authenticated this call.

    The key itself must never become the subject: subjects end up in logs and audit
    trails, and a credential in a log is a credential leaked. The last four
    characters are enough to tell two of a tenant's keys apart when revoking one.
    """
    return f"key_{api_key[-4:]}" if len(api_key) >= 4 else "key_????"


__all__ = ["PrincipalResolver"]
