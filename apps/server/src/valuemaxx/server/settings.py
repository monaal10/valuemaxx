"""Server settings — env-driven configuration for the runnable assembly (§5b).

:class:`ServerSettings` reads the deployment configuration from the environment (a
``.env`` file is honored) via pydantic-settings: the storage URL, the ingest
key->tenant map, the bind host/port, the webhook HMAC secret, and the content-
capture flag. Defaults boot a local SQLite store so ``create_app()`` runs with no
configuration; production overrides ``VALUEMAXX_DATABASE_URL`` (Postgres) and the
ingest keys via the environment.

The ingest keys map each ``X-API-Key`` to its tenant **UUID string** (tenancy is
identified by UUID, §3.2). The API-key authenticator resolves the tenant from the
key — never from the request body — so a caller can only ever act on its own
tenant. Secrets (the webhook secret, the ingest keys) come from the env/secret
store and are never committed (AGENTS.md §5).
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Zero-config local dev: when no ingest key is configured, the backend synthesizes this
# stable key -> tenant so the first run "just works". Both are FIXED (not random) so a
# restart reuses the same tenant and data persisted under it stays readable — never
# orphaned under a fresh random tenant. Configuring real keys turns this fallback off.
DEV_INGEST_KEY = "dev"
DEV_TENANT_ID = "00000000-0000-4000-8000-000000000001"


class ServerSettings(BaseSettings):
    """Environment-driven configuration for :func:`~valuemaxx.server.app.create_app`.

    Every field is overridable via a ``VALUEMAXX_``-prefixed environment variable
    (e.g. ``VALUEMAXX_DATABASE_URL``). ``ingest_keys`` is a JSON object mapping an
    ingest/API key to its tenant UUID string.
    """

    model_config = SettingsConfigDict(
        env_prefix="VALUEMAXX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="sqlite+aiosqlite:///./valuemaxx.db",
        description="SQLAlchemy async URL; Postgres in prod (postgresql+asyncpg://...).",
    )
    ingest_keys: dict[str, str] = Field(
        default_factory=dict,
        description="Ingest/API key -> tenant UUID string. Resolves the tenant per request.",
    )
    webhook_secret: str = Field(
        default="dev-webhook-secret",
        description="HMAC secret used to verify webhook_inbound (OTLP ingest) bodies.",
    )
    eval_job_token_secret: str = Field(
        default="",
        description=(
            "Secret that eval job tokens are derived from. A job token authorizes the "
            "gateway to serve a candidate configuration for one arm, so this belongs "
            "wherever a production database password does. Empty leaves the eval-run "
            "endpoints unmounted rather than deriving tokens from a guessable value."
        ),
    )
    gateway_control_key: str = Field(
        default="",
        description=(
            "Shared secret for telling the gateway which arms to serve during an "
            "autonomous eval run. Must match the gateway's own `control_key`. Empty "
            "means the eval gate cannot publish arms and refuses to run rather than "
            "measuring a candidate the gateway would serve the incumbent for."
        ),
    )
    eval_gate_margin: str = Field(
        default="0.05",
        description=(
            "How far below the incumbent's pass rate a candidate may sit on the "
            "customer's own suite and still clear the gate. An eval suite is a sample, "
            "so demanding an exact match would reject candidates on noise alone. A "
            "string, parsed as Decimal: a float default would bake a binary "
            "approximation into a threshold people reason about in percent."
        ),
    )
    sprites_base_url: str = Field(
        default="https://api.sprites.dev",
        description=(
            "The Sprites API to run eval sandboxes against. Configurable so a "
            "self-hosted deployment can point at its own, and so the upload path can be "
            "exercised end to end against a stub without reaching the real API."
        ),
    )
    sprites_token: str = Field(
        default="",
        description=(
            "Sprites API token, for running a customer's eval suite in a sandbox. Empty "
            "means no sandbox executor is available and the eval gate falls back to a "
            "runner in the customer's own CI."
        ),
    )
    eval_result_url: str = Field(
        default="",
        description=(
            "Where a customer's eval runner posts what it produced. Empty leaves the "
            "eval-run endpoints unmounted: a runner that cannot report has run a "
            "comparison nobody will ever see."
        ),
    )
    eval_judge_api_key: str = Field(
        default="",
        description=(
            "Anthropic key used ONLY for the eval judge/tokenizer (grading and the free "
            "count_tokens call). The CANDIDATE model's key is supplied per run as "
            "`candidate_secret_ref` and is never stored. Empty disables eval runs rather "
            "than silently grading with someone else's credentials."
        ),
    )
    console_dist: str = Field(
        default="",
        description=(
            "Directory holding the built console SPA. Empty (the default) serves the "
            "API alone, which is what a local backend or a test run wants."
        ),
    )
    secrets_key: str = Field(
        default="",
        description=(
            "Base64url of 32 bytes, used to encrypt customers' stored LLM provider keys. "
            "Lives here and never in the database, so a database dump alone decrypts "
            "nothing. Empty disables provider-key storage rather than encrypting with a "
            "default — a hardcoded key is the same as no key at all."
        ),
    )
    gateway_url: str = Field(
        default="https://gw.valuemaxx.dev",
        description=(
            "The gateway base URL handed to a user with a newly issued ingest key, and "
            "the one a customer's eval runner is told to send its arms through. The "
            "default is the address that actually resolves; a self-hosted deployment "
            "overrides it with its own gateway."
        ),
    )
    neon_auth_base_url: str = Field(
        default="",
        description=(
            "Upstream for the /api/auth/* proxy. Proxied rather than called directly from "
            "the browser so the session cookie is first-party — a third-party cookie is "
            "blocked outright by Safari and by every browser's strict mode."
        ),
    )
    run_migrations: bool = Field(
        default=True,
        description=(
            "Whether ASGI startup runs migrations. True suits local development and "
            "`valuemaxx up`, where the store is a SQLite file with no schema. Turn it "
            "OFF for a real deployment and run them once as a release step: a first "
            "migration against a remote Postgres takes far longer than a health "
            "check's grace period, so the machine is killed before it can pass — and "
            "with more than one machine, every boot races the others to apply the "
            "same migration with no lock between them."
        ),
    )
    host: str = Field(default="127.0.0.1", description="The bind host for the ASGI server.")
    port: int = Field(default=8000, description="The bind port for the ASGI server.")
    capture_content: bool = Field(
        default=False,
        description="Whether to capture prompt/completion content (off by default; PII).",
    )
    optimization_check_interval_seconds: float = Field(
        default=86400,
        gt=0,
        description=(
            "How often the continuous optimizer checks configured call sites for new evidence. "
            "Once a day, because this poll runs for the life of the process and every tick "
            "queries Postgres: at the old 300s default that was 8,640 queries a day, which kept "
            "managed Postgres permanently awake and burned a month of compute allowance on a "
            "question whose answer rarely changes. Policy cooldowns and the 15% hysteresis band "
            "already gate the paid work, so a shorter interval buys nothing it does not also pay "
            "for. Lower it explicitly if you want faster checks and are paying for the compute."
        ),
    )

    def webhook_secret_bytes(self) -> bytes:
        """The webhook secret as bytes (the signature verifier takes bytes)."""
        return self.webhook_secret.encode("utf-8")

    def is_using_dev_fallback(self) -> bool:
        """True iff the dev key->tenant is actually synthesized.

        Follows :meth:`resolved_ingest_keys` exactly rather than re-deriving the rule:
        the CLI prints the dev key when this is true, and printing one a deployment
        will not accept is worse than printing nothing.
        """
        return not self.ingest_keys and self._is_local_database()

    def resolved_ingest_keys(self) -> dict[str, str]:
        """The effective ingest-key -> tenant map the app authenticates against.

        Returns the configured ``ingest_keys`` as-is, or — when none are configured AND
        this is the local sqlite default — a single deterministic dev key
        (:data:`DEV_INGEST_KEY` -> :data:`DEV_TENANT_ID`) so ``valuemaxx up`` is usable
        zero-config. There is still NO anonymous tenant: every request resolves a tenant
        from a key; the dev fallback just supplies a known one.

        A real deployment with no configured keys gets NONE. See the comment below.
        """
        if self.ingest_keys:
            return dict(self.ingest_keys)
        if not self._is_local_database():
            # FOUND IN PRODUCTION: `x-api-key: dev` authenticated against the live app,
            # because the fallback fired whenever no keys were CONFIGURED and nobody had
            # configured any. A deployment then accepted a key printed in this
            # repository and served the dev tenant to anyone who sent it.
            #
            # No keys at all is the safe answer for a real deployment: it locks the key
            # path down rather than opening a known one, and the console session path
            # still works, so an operator can sign in and issue real ones.
            return {}
        return {DEV_INGEST_KEY: DEV_TENANT_ID}

    def _is_local_database(self) -> bool:
        """Whether this looks like the zero-config local path the dev key exists for.

        The database is the best signal available: sqlite is what `valuemaxx up` uses
        with no configuration, and nobody points a real deployment at it.
        """
        return self.database_url.startswith("sqlite")


__all__ = ["DEV_INGEST_KEY", "DEV_TENANT_ID", "ServerSettings"]
