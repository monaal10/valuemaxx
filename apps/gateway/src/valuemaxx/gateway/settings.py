"""Gateway settings — env-driven configuration for the runnable proxy.

Deliberately small. The gateway holds no database, no credentials of its own and
no state: it needs to know where the backend is, what to bind, and how patient to
be with a provider. Everything else rides the request.
"""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    """Environment-driven configuration for the gateway.

    Every field is overridable via a ``VALUEMAXX_GATEWAY_``-prefixed environment
    variable (e.g. ``VALUEMAXX_GATEWAY_BACKEND``).
    """

    model_config = SettingsConfigDict(
        env_prefix="VALUEMAXX_GATEWAY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    backend: str = Field(
        default="",
        description="Base URL of the valuemaxx backend that receives spans and outcomes.",
    )
    upstreams: dict[str, str] = Field(
        default_factory=dict,
        description=(
            'Provider -> base URL overrides, as JSON: {"openai": "https://litellm.internal"}. '
            "For fronting a compatible endpoint — Azure OpenAI, LiteLLM, a self-hosted "
            "vLLM, an on-prem egress proxy — without changing what a caller sends. "
            "An unknown provider name is refused rather than ignored."
        ),
    )
    host: str = Field(default="127.0.0.1", description="The bind host for the ASGI server.")
    port: int = Field(default=8787, description="The bind port for the ASGI server.")
    connect_timeout_seconds: float = Field(default=10.0, gt=0)
    read_timeout_seconds: float = Field(
        default=600.0,
        gt=0,
        description=(
            "How long to wait between bytes from a provider. Generous on purpose: a "
            "long reasoning stream can go a minute between tokens, and httpx's default "
            "of five seconds would kill it mid-answer."
        ),
    )
    write_timeout_seconds: float = Field(default=60.0, gt=0)
    experiment_policy: str = Field(
        default="",
        description=(
            "The arms currently being measured, as JSON. Absent means this gateway is a "
            "pure proxy, which is what a deployment with no experiment configured gets."
        ),
    )
    control_key: str = Field(
        default="",
        description=(
            "Shared secret that lets the control plane replace this gateway's "
            "experiment policy at runtime. EMPTY MEANS THE ROUTE IS NOT MOUNTED: an "
            "endpoint that can change what a proxy forwards should not exist on a "
            "deployment that never intended to have one. Set it wherever a database "
            "password goes, and only where autonomous eval runs are wanted."
        ),
    )
    enforcement_enabled: bool = Field(
        default=False,
        description=(
            "The kill switch on the ONE thing that may change a request. Off by default: "
            "observe-only is the product's promise, and an experiment arm is the "
            "explicit, caller-addressed exception to it."
        ),
    )

    @field_validator("backend")
    @classmethod
    def _require_a_backend(cls, value: str) -> str:
        """A gateway with no backend proxies fine and captures nothing.

        It would pass every health check while silently dropping every span, which
        is the worst possible failure for a measurement product — you find out
        weeks later, from an empty dashboard. Refusing to start is kinder.
        """
        trimmed = value.strip().rstrip("/")
        if not trimmed:
            msg = (
                "VALUEMAXX_GATEWAY_BACKEND is required: a gateway with no backend captures nothing"
            )
            raise ValueError(msg)
        return trimmed


__all__ = ["GatewaySettings"]
