"""valuemaxx_github_installed_repo — what a GitHub App installation covers.

Revision ID: 0013
Revises: 0012
Create Date: 2026-09-01

Written to be a no-op on a fresh database, like 0002-0012: 0001 builds the whole schema
from the live MetaData, so the table already exists there.

Purely additive. Nothing reads it until a tenant installs the App.

It exists to supply the fact a human confirming an eval suite cannot know: the
repository's NUMERIC id, which the OIDC check compares because a name can be renamed and
re-registered by somebody else. The default branch is nullable — GitHub's installation
payload does not carry it, and unlike a numeric id an operator knows their own.

No installation token is stored. The installation ID is a public identifier; a token is
minted from it per use and never persisted.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_github_installed_repo"


def _has_table(bind: sa.Connection) -> bool:
    return _TABLE in sa.inspect(bind).get_table_names()


def upgrade() -> None:
    if _has_table(op.get_bind()):
        return
    op.create_table(
        _TABLE,
        sa.Column("repository", sa.String(), primary_key=True),
        # PART OF THE PRIMARY KEY, like every other tenant-scoped table (§3.2).
        sa.Column("tenant_id", sa.Uuid(), nullable=False, primary_key=True),
        sa.Column("repository_id", sa.String(), nullable=False),
        # Nullable: GitHub's installation payload does not carry it, and a plausible
        # "main" recorded here would be indistinguishable from a real answer later.
        sa.Column("default_branch", sa.String(), nullable=True),
        sa.Column("installation_id", sa.String(), nullable=False),
        sa.Column("installed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(f"ix_{_TABLE}_tenant", _TABLE, ["tenant_id"])
    # An inbound webhook arrives with no tenant; this is the index it acquires one
    # through, so it is on the hot path of every installation delivery.
    op.create_index(f"ix_{_TABLE}_installation", _TABLE, ["installation_id"])


def downgrade() -> None:
    if _has_table(op.get_bind()):
        op.drop_table(_TABLE)
