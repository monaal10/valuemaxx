"""``python -m valuemaxx.server`` — serve the assembly app with uvicorn.

Reads :class:`~valuemaxx.server.settings.ServerSettings` from the environment for
the bind host/port, then serves ``valuemaxx.server.app:app`` (the store opens, and
migrations run, on ASGI startup). Equivalent to
``uvicorn valuemaxx.server.app:app --host $VALUEMAXX_HOST --port $VALUEMAXX_PORT``.
"""

from __future__ import annotations

import socket

import uvicorn
from valuemaxx.server.settings import DEV_INGEST_KEY, ServerSettings

# Hosts that mean "every interface, both families". uvicorn cannot express that:
# given `--host ::` it calls `socket.create_server` WITHOUT `dualstack_ipv6`, which
# sets IPV6_V6ONLY on the socket and rejects IPv4 no matter what
# /proc/sys/net/ipv6/bindv6only says. On Fly that is not academic — the two paths
# into this app use different families, and binding either one alone breaks the
# other:
#   * `.internal` private networking (the capture gateway posting spans and
#     outcomes) resolves to IPv6 ONLY;
#   * the edge proxy's health check and public traffic arrive over IPv4.
# `0.0.0.0` silently dropped all telemetry for the life of the deployment; a plain
# `::` traded that for a failing health check and an unroutable console.
_DUAL_STACK_HOSTS = frozenset({"::", "*", "dual"})


def _dual_stack_socket(port: int) -> socket.socket:
    """Bind one socket that accepts IPv4 and IPv6, and hand it to uvicorn by fd."""
    if not socket.has_dualstack_ipv6():  # pragma: no cover - platform dependent
        raise RuntimeError(
            "dual-stack bind requested but this platform cannot do it; "
            "set VALUEMAXX_HOST to an explicit address"
        )
    return socket.create_server(
        ("", port), family=socket.AF_INET6, dualstack_ipv6=True, reuse_port=False
    )


def main() -> None:
    """Serve the assembly app with uvicorn using the env-configured host/port."""
    settings = ServerSettings()
    if settings.is_using_dev_fallback():
        # Zero-config (e.g. `docker run valuemaxx-backend` with no env): surface the
        # synthesized dev key in the startup logs so a user knows how to authenticate —
        # the container has no other way to tell them. Mirrors the CLI `up` hint.
        print(
            f'valuemaxx: no ingest key configured — using dev key "{DEV_INGEST_KEY}" '
            f'(send header "X-API-Key: {DEV_INGEST_KEY}"). '
            f"Set VALUEMAXX_INGEST_KEYS for your own keys.",
            flush=True,
        )
    if settings.host in _DUAL_STACK_HOSTS:
        with _dual_stack_socket(settings.port) as sock:
            uvicorn.run("valuemaxx.server.app:app", fd=sock.fileno())
        return
    uvicorn.run(
        "valuemaxx.server.app:app",
        host=settings.host,
        port=settings.port,
    )


if __name__ == "__main__":  # pragma: no cover - process entrypoint
    main()
