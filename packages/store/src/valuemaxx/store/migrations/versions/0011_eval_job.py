"""valuemaxx_eval_repo_binding + valuemaxx_eval_job — running a customer's own evals.

Revision ID: 0011
Revises: 0010
Create Date: 2026-08-31

Written to be a no-op on a fresh database, like 0002-0010: 0001 builds the whole
schema from the live MetaData, so both tables already exist there.

Purely additive. Nothing reads either table until a customer confirms an eval suite,
so a deployment that never turns the eval gate on never touches them.

No job token is stored and none ever will be. The token is what authorizes the gateway
to serve a candidate configuration for an arm, so only its SHA-256 is kept — exactly as
for an ingest key or a connection's inbound URL.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BINDING = "valuemaxx_eval_repo_binding"
_JOB = "valuemaxx_eval_job"


def _has_table(bind: sa.Connection, table: str) -> bool:
    return table in sa.inspect(bind).get_table_names()


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_table(bind, _BINDING):
        op.create_table(
            _BINDING,
            # One binding per call site: "which repo and command do these evals live in"
            # has exactly one answer, and a second row would make dispatch ambiguous.
            sa.Column("call_site_id", sa.String(), primary_key=True),
            # PART OF THE PRIMARY KEY, like every other tenant-scoped table (§3.2).
            sa.Column("tenant_id", sa.Uuid(), nullable=False, primary_key=True),
            sa.Column("repository", sa.String(), nullable=False),
            # The NUMERIC id is what the OIDC check compares. A repository name can be
            # renamed, freed and re-registered by someone else; this cannot.
            sa.Column("repository_id", sa.String(), nullable=False),
            sa.Column("default_branch", sa.String(), nullable=False),
            sa.Column("spec", sa.JSON(), nullable=False),
            sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(f"ix_{_BINDING}_tenant", _BINDING, ["tenant_id"])

    if not _has_table(bind, _JOB):
        op.create_table(
            _JOB,
            sa.Column("job_id", sa.String(), primary_key=True),
            sa.Column("tenant_id", sa.Uuid(), nullable=False, primary_key=True),
            sa.Column("experiment_id", sa.String(), nullable=False),
            sa.Column("call_site_id", sa.String(), nullable=False),
            # Unique GLOBALLY: resolving a presented token is how a job arriving from a
            # customer's CI learns which tenant it belongs to, so a hash that existed
            # twice would be a run belonging to two tenants.
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("arms", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(f"ix_{_JOB}_token", _JOB, ["token_hash"])
        op.create_index(f"ix_{_JOB}_tenant", _JOB, ["tenant_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if _has_table(bind, _JOB):
        op.drop_table(_JOB)
    if _has_table(bind, _BINDING):
        op.drop_table(_BINDING)
