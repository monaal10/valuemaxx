"""``python -m valuemaxx.gateway`` — serve the capture gateway with uvicorn.

Reads :class:`~valuemaxx.gateway.settings.GatewaySettings` from the environment
for the bind host/port and the backend address, then serves the proxy.
"""

from __future__ import annotations

import logging

import uvicorn
from valuemaxx.gateway.access_log import redact_secrets_in_access_log
from valuemaxx.gateway.settings import GatewaySettings
from valuemaxx.gateway.wiring import create_app


def install_access_log_redaction() -> None:
    """Scrub credentials out of uvicorn's access log before it can write one.

    Gemini puts the API key in the query string, so without this the proxy logs a
    customer's provider credential on every call.
    """
    logging.getLogger("uvicorn.access").addFilter(redact_secrets_in_access_log)


def main() -> None:
    """Serve the gateway with uvicorn using the env-configured host/port."""
    settings = GatewaySettings()
    install_access_log_redaction()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":  # pragma: no cover - process entrypoint
    main()
