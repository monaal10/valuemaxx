"""The table schema — the STORE-1 migration sub-barrier artifact (§9, §3.2).

One :class:`~sqlalchemy.MetaData` holding every table, mirroring the core domain
models one-to-one. This module is the single source the alembic migrations and the
``env.py`` ``target_metadata`` both point at, so ``alembic upgrade head`` followed
by ``--autogenerate`` yields an empty diff (the ``migration_no_autogen_drift``
conformance rule).

Schema invariants encoded here:
  * every table has ``tenant_id UUID NOT NULL`` plus a leading ``tenant_id`` index —
    row-level tenant scope is structural (§3.2);
  * money is ``NUMERIC(20, 10)`` (never ``Float``) — see :mod:`valuemaxx.store.types_pg`;
  * timestamps are ``TIMESTAMP(timezone=True)`` — naive datetimes are unstorable;
  * ``valuemaxx_cost_event`` has ``UNIQUE(tenant_id, run_id, attempt_id)`` — the
    idempotency key that drives the at-least-once upsert (M7);
  * ``valuemaxx_outcome_event`` has ``UNIQUE(tenant_id, correlation_id)`` — dedup on
    the round-tripped correlation id;
  * ``valuemaxx_reconciliation_record`` is **append-only**: primary key only, NO
    unique constraint, because reconciliation is additive and never an UPDATE (§5.3);
  * the raw-replay payloads (``raw``/``entity_keys``/``payload``) are JSON(B), so
    arbitrary nested structure round-trips unmodified for replay (§9).

Table identifiers carry the ``valuemaxx_`` prefix (the project's canonical
identity) so they never collide with an application's own tables in a shared schema.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    text,
)
from valuemaxx.store.types_pg import jsonb, money

if TYPE_CHECKING:
    from uuid import UUID

metadata = MetaData()


def _tenant_id_column() -> Column[UUID]:
    """The required ``tenant_id`` — part of every table's primary key (§3.2).

    Making ``tenant_id`` a primary-key column means the natural id is unique *within*
    a tenant, never across tenants: two tenants can carry the same logical run/outcome
    id without one clobbering the other, and the composite key makes cross-tenant
    collision structurally impossible rather than a query-discipline concern.
    """
    return Column("tenant_id", Uuid(), nullable=False, primary_key=True)


run = Table(
    "valuemaxx_run",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("agent_name", String(), nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("ended_at", DateTime(timezone=True), nullable=True),
    # entity_keys is a JSON list of [type, value] pairs (a frozenset of tuples in core).
    Column("entity_keys", jsonb(), nullable=False),
    # nullable: most traffic is not an arm of anything.
    Column("experiment", String(), nullable=True),
    Column("variant", String(), nullable=True),
    Column("app", String(), nullable=True),
    Index("ix_valuemaxx_run_tenant", "tenant_id"),
)


entity_alias = Table(
    "valuemaxx_entity_alias",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    # Entity keys are (type, value) pairs; stored split so either side is indexable.
    Column("source_type", String(), nullable=False),
    Column("source_value", String(), nullable=False),
    Column("target_type", String(), nullable=False),
    Column("target_value", String(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    # An alias asserted twice is the same claim, not a second one — at-least-once
    # senders must not multiply the closure they are resolved against.
    UniqueConstraint(
        "tenant_id",
        "source_type",
        "source_value",
        "target_type",
        "target_value",
        name="uq_valuemaxx_entity_alias_edge",
    ),
    Index("ix_valuemaxx_entity_alias_tenant", "tenant_id"),
)


ingest_key = Table(
    "valuemaxx_ingest_key",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    # The hash, never the key. Unique GLOBALLY rather than per tenant: resolving a
    # key is how a request discovers which tenant it belongs to, so a hash that
    # existed twice would be a request that belongs to two tenants.
    Column("key_hash", String(64), nullable=False, unique=True),
    Column("fingerprint", String(), nullable=False),
    Column("label", String(), nullable=False, server_default=""),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    # The hot path: every captured span resolves its tenant through this index.
    Index("ix_valuemaxx_ingest_key_hash", "key_hash"),
    Index("ix_valuemaxx_ingest_key_tenant", "tenant_id"),
)


provider_key = Table(
    "valuemaxx_provider_key",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("provider", String(32), nullable=False),
    # The sealed key. The master key is in the environment, never here, so a dump of
    # this table on its own decrypts nothing.
    Column("ciphertext", String(), nullable=False),
    Column("nonce", String(), nullable=False),
    Column("last_four", String(4), nullable=False),
    Column("label", String(), nullable=False, server_default=""),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    # One live key per provider per tenant. Saving a new one replaces the old, which
    # is what "update my OpenAI key" means; history is kept by revoking, not by
    # accumulating rows that a resolver would then have to choose between.
    UniqueConstraint("tenant_id", "provider", name="uq_valuemaxx_provider_key_tenant_provider"),
    Index("ix_valuemaxx_provider_key_tenant", "tenant_id"),
)


connection = Table(
    "valuemaxx_connection",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("provider", String(64), nullable=False),
    Column("status", String(16), nullable=False),
    # The hash, never the token. Unique GLOBALLY for the same reason an ingest key's
    # is: resolving an inbound token is how a webhook discovers which tenant it
    # belongs to, so a hash that existed twice would be a delivery belonging to two.
    Column("inbound_token_hash", String(64), nullable=False, unique=True),
    Column("fingerprint", String(), nullable=False),
    Column("label", String(), nullable=False, server_default=""),
    # The provider's own signing secret, sealed under the master key that lives in the
    # environment. Null until the customer pastes it back from the provider.
    Column("signing_secret_ciphertext", String(), nullable=True),
    Column("signing_secret_nonce", String(), nullable=True),
    Column("created_by", String(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    # Null until a verified delivery lands. This column is what makes "connected"
    # a fact rather than a claim about a URL we minted.
    Column("first_event_at", DateTime(timezone=True), nullable=True),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    # The hot path: every inbound webhook resolves its tenant through this index.
    Index("ix_valuemaxx_connection_token", "inbound_token_hash"),
    Index("ix_valuemaxx_connection_tenant", "tenant_id"),
)


cost_event = Table(
    "valuemaxx_cost_event",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("run_id", String(), nullable=False),
    Column("attempt_id", String(), nullable=False),
    Column("provider", String(), nullable=False),
    Column("model", String(), nullable=False),
    # the six token classes (§5.2), each a non-negative integer.
    Column("input_uncached", Integer(), nullable=False),
    Column("cache_read", Integer(), nullable=False),
    Column("cache_write_5m", Integer(), nullable=False),
    Column("cache_write_1h", Integer(), nullable=False),
    Column("output", Integer(), nullable=False),
    Column("reasoning", Integer(), nullable=False),
    Column("capture_granularity", String(), nullable=False),
    # the provenance honesty axis, denormalised onto the row.
    Column("provenance", String(), nullable=False),
    Column("reconciliation_record_id", String(), nullable=True),
    Column("provenance_note", String(), nullable=True),
    Column("cost_usd", money(), nullable=True),  # None when billing-uncertain (PTU, H10)
    Column("is_streaming", Boolean(), nullable=False),
    Column("partial_recovered", Boolean(), nullable=False),
    Column("billing_uncertain_abort", Boolean(), nullable=False),
    Column("provenance_warnings", jsonb(), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    # nullable: a producer that did not measure the attempt says nothing rather than 0ms.
    Column("latency_ms", Integer(), nullable=True),
    # Gateway-derived continuous-optimization stamp. All columns are nullable so
    # legacy/SDK events remain valid; the core model enforces hash completeness.
    Column("agent_name", String(), nullable=True),
    Column("call_site_id", String(), nullable=True),
    Column("system_hash", String(), nullable=True),
    Column("tools_hash", String(), nullable=True),
    Column("params_hash", String(), nullable=True),
    Column("config_identity", String(), nullable=True),
    Column("config_identity_weak", Boolean(), nullable=True),
    Column("http_status", Integer(), nullable=True),
    # Which arm of which comparison the GATEWAY served. Nullable because ordinary
    # traffic belongs to no experiment, and an empty string must not read as one.
    Column("experiment", String(), nullable=True),
    Column("variant", String(), nullable=True),
    # the idempotency key (M7) — at-least-once ingest never double-counts.
    UniqueConstraint(
        "tenant_id",
        "run_id",
        "attempt_id",
        name="uq_valuemaxx_cost_event_idem",
    ),
    Index("ix_valuemaxx_cost_event_tenant", "tenant_id"),
    Index("ix_valuemaxx_cost_event_run", "tenant_id", "run_id"),
    Index(
        "ix_valuemaxx_cost_event_call_site_config",
        "tenant_id",
        "call_site_id",
        "config_identity",
        "occurred_at",
    ),
    # Counting what each arm actually served is the false-parity guard, and it runs
    # once per reported eval run rather than on the request path.
    Index("ix_valuemaxx_cost_event_experiment", "tenant_id", "experiment", "variant"),
    # match-key index for the reconciliation window scan (§5.3).
    Index("ix_valuemaxx_cost_event_matchkey", "provider", "model", "occurred_at"),
)


outcome_event = Table(
    "valuemaxx_outcome_event",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("name", String(), nullable=False),
    Column("signal_class", String(), nullable=False),
    Column("value", money(), nullable=True),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    # the (possibly unbound) outcome->run binding, denormalised.
    Column("bound_run_id", String(), nullable=True),
    Column("bound_tier", String(), nullable=True),
    Column("bound_by", String(), nullable=True),
    Column("entity_keys", jsonb(), nullable=False),
    Column("correlation_id", String(), nullable=True),
    Column("source", String(), nullable=False),
    Column("raw", jsonb(), nullable=False),
    # UNIQUE(tenant_id, correlation_id) — dedup on the round-tripped id. correlation_id
    # is nullable; standard SQL treats NULLs as distinct, so any number of unbound
    # outcomes (no correlation_id) coexist while a present correlation_id stays unique.
    UniqueConstraint(
        "tenant_id",
        "correlation_id",
        name="uq_valuemaxx_outcome_event_correlation",
    ),
    Index("ix_valuemaxx_outcome_event_tenant", "tenant_id"),
)


attribution_result = Table(
    "valuemaxx_attribution_result",
    metadata,
    # one result per (tenant, outcome) — outcome_id is the natural key.
    Column("outcome_id", String(), primary_key=True),
    _tenant_id_column(),
    Column("run_id", String(), nullable=True),
    Column("tier", String(), nullable=True),
    Column("bound_by", String(), nullable=True),
    Column("candidates", jsonb(), nullable=False),
    Column("review_required", Boolean(), nullable=False),
    Index("ix_valuemaxx_attribution_result_tenant", "tenant_id"),
)


reconciliation_record = Table(
    "valuemaxx_reconciliation_record",
    metadata,
    # PRIMARY KEY only — NO unique constraint: this table is append-only (§5.3).
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    # match_key = (provider, project/workspace, model, token_class, day).
    Column("match_provider", String(), nullable=False),
    Column("match_project", String(), nullable=False),
    Column("match_model", String(), nullable=False),
    Column("match_token_class", String(), nullable=False),
    Column("match_day", String(), nullable=False),
    Column("estimated_total", money(), nullable=False),
    Column("billed_total", money(), nullable=False),
    Column("proration_factor", money(), nullable=False),
    Column("drift_pct", money(), nullable=False),
    Column("drift_cause_ranked", jsonb(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_valuemaxx_reconciliation_record_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_reconciliation_record_matchkey",
        "tenant_id",
        "match_provider",
        "match_project",
        "match_model",
        "match_token_class",
        "match_day",
    ),
)


allocation_line = Table(
    "valuemaxx_allocation_line",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("run_id", String(), nullable=False),
    Column("ordinal", Integer(), nullable=False),  # preserves line order within a run
    Column("tier", String(), nullable=False),
    Column("label", String(), nullable=False),
    Column("amount_usd", money(), nullable=False),
    Column("allocation_key", String(), nullable=True),
    Column("confidence", String(), nullable=False),
    Column("sensitivity_pct", money(), nullable=True),
    Column("rule_version", String(), nullable=True),
    Column("quarantined", Boolean(), nullable=False),
    Index("ix_valuemaxx_allocation_line_tenant", "tenant_id"),
    Index("ix_valuemaxx_allocation_line_run", "tenant_id", "run_id"),
)


allocation_rollup = Table(
    "valuemaxx_allocation_rollup",
    metadata,
    # one rollup per (tenant, run); the full AllocatedRollup is stored as JSON so the
    # nested confidence (H7) + provenance_breakdown + pct_unallocated round-trip exactly.
    Column("run_id", String(), primary_key=True),
    _tenant_id_column(),
    Column("payload", jsonb(), nullable=False),
    Index("ix_valuemaxx_allocation_rollup_tenant", "tenant_id"),
)


raw_record = Table(
    "valuemaxx_raw_record",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    # the JSONB payload preserved unmodified for inference-matching + replay (§9).
    Column("payload", jsonb(), nullable=False),
    Column("entity_keys", jsonb(), nullable=False),
    Index("ix_valuemaxx_raw_record_tenant", "tenant_id"),
)


eval_dataset = Table(
    "valuemaxx_eval_dataset",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("name", String(), nullable=False),
    Column("version", Integer(), nullable=False),
    Column("cases", jsonb(), nullable=False),
    Index("ix_valuemaxx_eval_dataset_tenant", "tenant_id"),
)


eval_recommendation = Table(
    "valuemaxx_eval_recommendation",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("recommended_model", String(), nullable=True),
    Column("incumbent_model", String(), nullable=False),
    Column("grade", String(), nullable=False),
    Column("label_source", String(), nullable=False),
    Column("payload", jsonb(), nullable=False),  # the full recommendation artifact
    Index("ix_valuemaxx_eval_recommendation_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_eval_recommendation_incumbent",
        "tenant_id",
        "incumbent_model",
    ),
)


review_queue = Table(
    "valuemaxx_review_queue",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("item", jsonb(), nullable=False),
    Column("enqueued_at", DateTime(timezone=True), nullable=False),
    Index("ix_valuemaxx_review_queue_tenant", "tenant_id"),
)


optimization_policy = Table(
    "valuemaxx_optimization_policy",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("call_site_id", String(), nullable=False),
    Column("enabled", Boolean(), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("payload", jsonb(), nullable=False),
    UniqueConstraint(
        "tenant_id",
        "call_site_id",
        name="uq_valuemaxx_optimization_policy_call_site",
    ),
    Index("ix_valuemaxx_optimization_policy_tenant", "tenant_id"),
)


optimization_cycle = Table(
    "valuemaxx_optimization_cycle",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("policy_id", String(), nullable=False),
    Column("call_site_id", String(), nullable=False),
    Column("state", String(), nullable=False),
    Column("checked_at", DateTime(timezone=True), nullable=False),
    Column("payload", jsonb(), nullable=False),
    Index("ix_valuemaxx_optimization_cycle_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_optimization_cycle_call_site",
        "tenant_id",
        "call_site_id",
        "checked_at",
    ),
    Index(
        "uq_valuemaxx_optimization_cycle_running_call_site",
        "tenant_id",
        "call_site_id",
        unique=True,
        postgresql_where=text("state = 'running'"),
        sqlite_where=text("state = 'running'"),
    ),
)


optimization_baseline = Table(
    "valuemaxx_optimization_baseline",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("call_site_id", String(), nullable=False),
    Column("status", String(), nullable=False),
    Column("activated_at", DateTime(timezone=True), nullable=False),
    Column("payload", jsonb(), nullable=False),
    Index("ix_valuemaxx_optimization_baseline_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_optimization_baseline_call_site",
        "tenant_id",
        "call_site_id",
        "activated_at",
    ),
)


optimization_finding = Table(
    "valuemaxx_optimization_finding",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("call_site_id", String(), nullable=False),
    Column("kind", String(), nullable=False),
    Column("estimated_savings_usd", money(), nullable=True),
    Column("payload", jsonb(), nullable=False),
    Index("ix_valuemaxx_optimization_finding_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_optimization_finding_call_site",
        "tenant_id",
        "call_site_id",
    ),
)


optimization_frontier = Table(
    "valuemaxx_optimization_frontier",
    metadata,
    # A frontier entry has no domain id. The ordinal is its stable identity within
    # one replace-for-call-site projection and also preserves display order.
    Column("call_site_id", String(), primary_key=True),
    Column("ordinal", Integer(), primary_key=True),
    _tenant_id_column(),
    Column("status", String(), nullable=False),
    Column("evidence_tier", Integer(), nullable=False),
    Column("cost_per_unit", money(), nullable=False),
    Column("payload", jsonb(), nullable=False),
    Index("ix_valuemaxx_optimization_frontier_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_optimization_frontier_call_site",
        "tenant_id",
        "call_site_id",
        "ordinal",
    ),
)


optimization_experiment = Table(
    "valuemaxx_optimization_experiment",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("call_site_id", String(), nullable=False),
    Column("state", String(), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("payload", jsonb(), nullable=False),
    Index("ix_valuemaxx_optimization_experiment_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_optimization_experiment_call_site",
        "tenant_id",
        "call_site_id",
        "started_at",
    ),
    # Partial uniqueness permits retained terminal history while structurally
    # preventing two experiments from controlling the same traffic concurrently.
    Index(
        "uq_valuemaxx_optimization_experiment_active_call_site",
        "tenant_id",
        "call_site_id",
        unique=True,
        postgresql_where=text("state IN ('pending', 'running', 'held')"),
        sqlite_where=text("state IN ('pending', 'running', 'held')"),
    ),
)


optimization_deployment = Table(
    "valuemaxx_optimization_deployment",
    metadata,
    Column("id", String(), primary_key=True),
    _tenant_id_column(),
    Column("call_site_id", String(), nullable=False),
    Column("kill_switch_active", Boolean(), nullable=False),
    Column("authorized_at", DateTime(timezone=True), nullable=False),
    Column("payload", jsonb(), nullable=False),
    Index("ix_valuemaxx_optimization_deployment_tenant", "tenant_id"),
    Index(
        "ix_valuemaxx_optimization_deployment_call_site",
        "tenant_id",
        "call_site_id",
        "authorized_at",
    ),
)


eval_repo_binding = Table(
    "valuemaxx_eval_repo_binding",
    metadata,
    # One binding per call site: "which repo and command do this call site's evals live
    # in" has exactly one answer, and a second row would make dispatch ambiguous.
    Column("call_site_id", String(), primary_key=True),
    _tenant_id_column(),
    # Descriptive only - a repo name, an artifact digest, whatever the customer
    # recognises. Never used to authorize a run.
    Column("source", String(), nullable=False),
    # The runner spec a human confirmed: argv, output file, format, base-url variables.
    Column("spec", jsonb(), nullable=False),
    Column("confirmed_at", DateTime(timezone=True), nullable=False),
    Index("ix_valuemaxx_eval_repo_binding_tenant", "tenant_id"),
)


eval_artifact = Table(
    "valuemaxx_eval_artifact",
    metadata,
    # One artifact per call site, like the binding above and for the same reason: "which
    # suite runs for this call site" must have exactly one answer. An upload replaces.
    Column("call_site_id", String(), primary_key=True),
    _tenant_id_column(),
    # The sandbox and the exact checkpoint restored before every run. Stored as the pair
    # because a checkpoint is scoped to its sprite and means nothing without it.
    Column("sprite", String(), nullable=False),
    Column("checkpoint", String(), nullable=False),
    Column("egress", String(), nullable=False),
    # Empty for gateway_only. Stored rather than recomputed so what a run was permitted
    # is a recorded fact and not a re-derivation from whatever the tier means today.
    Column("allowed_hosts", jsonb(), nullable=False),
    Column("spec", jsonb(), nullable=False),
    Column("built_at", DateTime(timezone=True), nullable=False),
    Index("ix_valuemaxx_eval_artifact_tenant", "tenant_id"),
)


eval_job = Table(
    "valuemaxx_eval_job",
    metadata,
    Column("job_id", String(), primary_key=True),
    _tenant_id_column(),
    Column("experiment_id", String(), nullable=False),
    Column("call_site_id", String(), nullable=False),
    # The HASH, never the token. The token authorizes the gateway to serve an arm, so
    # storing it would make read access to this table enough to serve yourself a
    # candidate configuration. Unique globally for the same reason an ingest key's is:
    # resolving a presented token is how a job discovers its tenant, so a hash that
    # existed twice would be a run belonging to two.
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("arms", jsonb(), nullable=False),
    Column("status", String(16), nullable=False),
    Column("issued_at", DateTime(timezone=True), nullable=False),
    Column("deadline", DateTime(timezone=True), nullable=False),
    Index("ix_valuemaxx_eval_job_token", "token_hash"),
    Index("ix_valuemaxx_eval_job_tenant", "tenant_id"),
)


__all__ = [
    "allocation_line",
    "allocation_rollup",
    "attribution_result",
    "connection",
    "cost_event",
    "eval_artifact",
    "eval_dataset",
    "eval_job",
    "eval_recommendation",
    "eval_repo_binding",
    "metadata",
    "optimization_baseline",
    "optimization_cycle",
    "optimization_deployment",
    "optimization_experiment",
    "optimization_finding",
    "optimization_frontier",
    "optimization_policy",
    "outcome_event",
    "raw_record",
    "reconciliation_record",
    "review_queue",
    "run",
]

# Campaign provenance is first receipt per tenant, never a canonical-company claim.
acquisition = Table(
    "valuemaxx_acquisition",
    metadata,
    _tenant_id_column(),
    Column("source", String(32), nullable=False),
    Column("campaign", String(64), nullable=True),
    Column("received_at", DateTime(timezone=True), nullable=False),
)
Index("ix_valuemaxx_acquisition_tenant", acquisition.c.tenant_id)
