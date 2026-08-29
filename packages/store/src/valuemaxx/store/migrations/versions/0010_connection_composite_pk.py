"""Repair valuemaxx_connection's primary key to (id, tenant_id).

Revision ID: 0010
Revises: 0009
Create Date: 2026-08-29

0009 created the table with a primary key of (id) alone: its hand-written DDL omitted
`primary_key=True` on tenant_id, which every other tenant-scoped table carries (§3.2).

Two consequences, and the second is the reason this is a repair rather than a tidy-up.
Every upsert on the table targets ON CONFLICT (tenant_id, id), and Postgres rejects a
conflict target with no matching unique index — so `create_connection` failed outright.
And the composite key is what makes a cross-tenant id collision structurally impossible
rather than a thing we hope does not happen.

A fresh database never had the problem: 0001 builds the schema from the live MetaData,
where the column is correct, and 0009 no-ops. Only a database that actually ran 0009's
DDL is affected, which is any deployed one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_connection"


def _pk(bind: sa.Connection) -> tuple[str, list[str]] | None:
    inspector = sa.inspect(bind)
    if _TABLE not in inspector.get_table_names():
        return None
    constraint = inspector.get_pk_constraint(_TABLE)
    name = constraint.get("name")
    return (str(name), list(constraint.get("constrained_columns") or [])) if name else None


def upgrade() -> None:
    bind = op.get_bind()
    found = _pk(bind)
    if found is None:
        return
    name, columns = found
    if set(columns) == {"id", "tenant_id"}:
        return
    op.drop_constraint(name, _TABLE, type_="primary")
    op.create_primary_key(f"{_TABLE}_pkey", _TABLE, ["id", "tenant_id"])


def downgrade() -> None:
    """Deliberately not reversible.

    Going back to a single-column key would reintroduce the cross-tenant collision this
    exists to remove, and on a table with rows from two tenants sharing an id it could
    not succeed anyway.
    """
