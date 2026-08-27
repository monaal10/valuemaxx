"""``python -m valuemaxx.gateway`` — serve the capture gateway with uvicorn.

Reads :class:`~valuemaxx.gateway.settings.GatewaySettings` from the environment
for the bind host/port and the backend address, then serves the proxy.
"""

from __future__ import annotations

import uvicorn
from valuemaxx.gateway.settings import GatewaySettings
from valuemaxx.gateway.wiring import create_app


def main() -> None:
    """Serve the gateway with uvicorn using the env-configured host/port."""
    settings = GatewaySettings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":  # pragma: no cover - process entrypoint
    main()
