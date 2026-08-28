"""Keep customer credentials out of our own logs.

Most providers carry the API key in a header, which never reaches the access log.
Google does not: the Gemini endpoint takes ``?key=<secret>`` in the query string,
so a proxied call arrives with a customer's provider credential in the URL. uvicorn
writes the full request line — query string and all — to stdout, and on a hosted
deployment that goes to log storage and is retained.

Redacting rather than switching the access log off keeps the one thing it is good
for: seeing which upstream was called, and whether it answered.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    import logging
    from collections.abc import Mapping

#: Parameter names that carry a credential. Matched case-insensitively against the
#: query string only, so a path segment called ``token`` is untouched.
_SECRET_PARAMS: Final = ("key", "api_key", "apikey", "access_token", "token", "auth")

_SECRET_QUERY = re.compile(
    r"(?i)\b(" + "|".join(re.escape(p) for p in _SECRET_PARAMS) + r")=[^&\s]+"
)

REDACTED: Final = "[redacted]"


def redact_query_secrets(path: str) -> str:
    """Replace credential-bearing query values in ``path``, keeping the rest."""
    query_start = path.find("?")
    if query_start == -1:
        return path
    head, query = path[:query_start], path[query_start:]
    return head + _SECRET_QUERY.sub(rf"\1={REDACTED}", query)


def redact_secrets_in_access_log(record: logging.LogRecord) -> bool:
    """A :class:`logging.Filter` callable for uvicorn's ``uvicorn.access`` logger.

    uvicorn passes the request as positional args
    ``(client_addr, method, full_path, http_version, status_code)``. We rewrite the
    path in place and always keep the record — this scrubs, it does not suppress.
    """
    args: tuple[object, ...] | Mapping[str, object] | None = record.args
    if isinstance(args, tuple) and len(args) >= 3:
        path = args[2]
        if isinstance(path, str):
            record.args = (*args[:2], redact_query_secrets(path), *args[3:])
    return True


__all__ = ["REDACTED", "redact_query_secrets", "redact_secrets_in_access_log"]
