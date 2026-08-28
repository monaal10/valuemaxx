"""How an ASGI process binds its socket — shared because both processes need it.

Extracted rather than copied: the backend and the capture gateway are deliberately
separate images with separate deploys, and each needs the same non-obvious bind. A
second copy is a second place to get it wrong, and getting it wrong is silent.

The trap it exists for: uvicorn cannot express "every interface, both families".
Given ``--host ::`` it calls ``socket.create_server`` WITHOUT ``dualstack_ipv6``,
which sets ``IPV6_V6ONLY`` on the socket and refuses IPv4 no matter what
``/proc/sys/net/ipv6/bindv6only`` says. On Fly that is not academic — the two paths
into a machine use different families, and binding either one alone breaks the
other:

* ``<app>.internal`` private networking (one app calling another) is IPv6 ONLY;
* the edge proxy's health check and public traffic arrive over IPv4.

``0.0.0.0`` silently drops everything arriving privately; a plain ``::`` trades that
for a failing health check and an unroutable public app. Only a socket built with
``dualstack_ipv6=True`` and handed to uvicorn by fd serves both.
"""

from __future__ import annotations

import socket

# Hosts that mean "every interface, both families".
DUAL_STACK_HOSTS = frozenset({"::", "*", "dual"})


def dual_stack_socket(port: int) -> socket.socket:
    """Bind one socket that accepts IPv4 and IPv6, for uvicorn to take by fd."""
    if not socket.has_dualstack_ipv6():  # pragma: no cover - platform dependent
        raise RuntimeError(
            "dual-stack bind requested but this platform cannot do it; "
            "set the bind host to an explicit address"
        )
    return socket.create_server(
        ("", port), family=socket.AF_INET6, dualstack_ipv6=True, reuse_port=False
    )


__all__ = ["DUAL_STACK_HOSTS", "dual_stack_socket"]
