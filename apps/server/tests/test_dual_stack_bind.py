"""The bind must accept BOTH families, or one of the two paths into the app dies.

The ratchet for the outage where `VALUEMAXX_HOST=0.0.0.0` bound IPv4 only: Fly's
`.internal` private network is IPv6-only, so every span and outcome the capture
gateway posted was refused at the TCP level while the public edge kept working and
nothing alerted. Swapping to a plain `::` merely inverted it, because uvicorn sets
IPV6_V6ONLY. Only a socket built with `dualstack_ipv6=True` serves both.
"""

import socket

from valuemaxx.server.__main__ import _DUAL_STACK_HOSTS, _dual_stack_socket


def test_dual_stack_socket_accepts_ipv4_and_ipv6() -> None:
    sock = _dual_stack_socket(0)
    try:
        port = sock.getsockname()[1]
        sock.listen(5)
        families = (
            (socket.AF_INET, ("127.0.0.1", port)),
            (socket.AF_INET6, ("::1", port)),
        )
        for family, addr in families:
            client = socket.socket(family, socket.SOCK_STREAM)
            client.settimeout(3)
            try:
                client.connect(addr)
            finally:
                client.close()
    finally:
        sock.close()


def test_only_wildcard_hosts_take_the_dual_stack_path() -> None:
    assert "::" in _DUAL_STACK_HOSTS
    # `0.0.0.0` must NOT be silently upgraded: an operator who names an explicit
    # family is entitled to get exactly it.
    assert "0.0.0.0" not in _DUAL_STACK_HOSTS
