"""valuemaxx_connection — an inbound connection to a third-party app.

Revision ID: 0009
Revises: 0008
Create Date: 2026-08-29

Written to be a no-op on a fresh database, like 0002-0008: 0001 builds the whole
schema from the live MetaData, so the table already exists there.

Purely additive. Nothing reads this table until a connection is created, so a
deployment that never connects an app never touches it.

No OAuth token is stored here and none ever will be. The inbound URL IS the
credential and only its SHA-256 hash is kept, exactly as for an ingest key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_connection"


def _has_table(bind: sa.Connection) -> bool:
    return _TABLE in sa.inspect(bind).get_table_names()


def upgrade() -> None:
    if _has_table(op.get_bind()):
        return
    op.create_table(
        _TABLE,
        sa.Column("id", sa.String(), primary_key=True),
        # PART OF THE PRIMARY KEY, like every other tenant-scoped table (§3.2).
        # Omitting primary_key here left the live table with a PK of (id) alone, which
        # broke every upsert whose ON CONFLICT targets (tenant_id, id) and quietly
        # dropped the structural guarantee that two tenants cannot collide on an id.
        sa.Column("tenant_id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        # Unique GLOBALLY: resolving an inbound token is how a webhook learns which
        # tenant it belongs to, so a hash that existed twice would be a delivery
        # belonging to two tenants.
        sa.Column("inbound_token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False, server_default=""),
        # The provider's own signing secret, sealed. The master key is in the
        # environment, never here, so a dump of this table decrypts nothing.
        sa.Column("signing_secret_ciphertext", sa.String(), nullable=True),
        sa.Column("signing_secret_nonce", sa.String(), nullable=True),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        # Null until a verified delivery lands. This column is what makes "connected"
        # a fact rather than a claim about a URL we minted.
        sa.Column("first_event_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(f"ix_{_TABLE}_token", _TABLE, ["inbound_token_hash"])
    op.create_index(f"ix_{_TABLE}_tenant", _TABLE, ["tenant_id"])


def downgrade() -> None:
    if _has_table(op.get_bind()):
        op.drop_table(_TABLE)
