"""valuemaxx_provider_key — a customer's encrypted LLM provider keys.

Revision ID: 0007
Revises: 0006
Create Date: 2026-08-27

Purely additive, and a no-op on a fresh database like 0002-0006.

No key material is in this table in usable form. The ciphertext is sealed under a
master key that lives in the environment (``VALUEMAXX_SECRETS_KEY``) and never in
the database, so a dump of this table on its own decrypts nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_provider_key"


def _has_table(bind: sa.Connection) -> bool:
    return _TABLE in sa.inspect(bind).get_table_names()


def upgrade() -> None:
    if _has_table(op.get_bind()):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        # Part of the primary key, like every other tenant-scoped table (§3.2).
        # Without it this DDL would create a single-column key on any database where
        # the table did not already exist, breaking ON CONFLICT (tenant_id, id) and
        # dropping the guarantee that two tenants cannot collide on one id.
        sa.Column("tenant_id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("ciphertext", sa.String(), nullable=False),
        sa.Column("nonce", sa.String(), nullable=False),
        sa.Column("last_four", sa.String(4), nullable=False),
        sa.Column("label", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        # One live key per provider per tenant. Without this, "update my key" would
        # accumulate rows and the resolver would have to pick one — a coin flip.
        sa.UniqueConstraint(
            "tenant_id", "provider", name="uq_valuemaxx_provider_key_tenant_provider"
        ),
    )
    op.create_index(f"ix_{_TABLE}_tenant", _TABLE, ["tenant_id"])


def downgrade() -> None:
    if _has_table(op.get_bind()):
        op.drop_table(_TABLE)
