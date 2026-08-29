"""valuemaxx_ingest_key — the stored half of an issued ingest key.

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-27

Written to be a no-op on a fresh database, like 0002-0005: 0001 builds the whole
schema from the live MetaData, so the table already exists there.

Purely additive, and nothing is backfilled. Keys configured through the environment
keep working exactly as before — the resolver checks the configured map first and
only then this table, so a deployment that never issues a key never touches it.

The key itself is not here and never will be. Only a SHA-256 hash is stored.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_ingest_key"


def _has_table(bind: sa.Connection) -> bool:
    return _TABLE in sa.inspect(bind).get_table_names()


def upgrade() -> None:
    if _has_table(op.get_bind()):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        # UUID, matching every other table's tenant_id — a String column here would
        # accept the value and then mismatch every tenant-scoped join.
        # Part of the primary key, like every other tenant-scoped table (§3.2).
        # Without it this DDL would create a single-column key on any database where
        # the table did not already exist, breaking ON CONFLICT (tenant_id, id) and
        # dropping the guarantee that two tenants cannot collide on one id.
        sa.Column("tenant_id", sa.Uuid(), nullable=False, primary_key=True),
        # Unique GLOBALLY, not per tenant: resolving a key is how a request learns
        # which tenant it belongs to, so a hash that existed twice would be a
        # request belonging to two tenants.
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    # The hot path: every captured span resolves its tenant through this index.
    op.create_index(f"ix_{_TABLE}_hash", _TABLE, ["key_hash"])
    op.create_index(f"ix_{_TABLE}_tenant", _TABLE, ["tenant_id"])


def downgrade() -> None:
    if _has_table(op.get_bind()):
        op.drop_table(_TABLE)
