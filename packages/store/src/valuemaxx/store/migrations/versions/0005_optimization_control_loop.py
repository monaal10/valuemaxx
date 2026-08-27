"""Persistent policies and cycles for the continuous optimization control loop.

Revision ID: 0005
Revises: 0004
Create Date: 2026-08-27
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op
from valuemaxx.store.tables import optimization_cycle, optimization_policy

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES: tuple[sa.Table, ...] = (optimization_policy, optimization_cycle)


def upgrade() -> None:
    """Create durable policy and cycle tables when upgrading an existing store."""
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    for table in _TABLES:
        if table.name not in existing:
            table.create(bind=bind)


def downgrade() -> None:
    """Remove control-loop tables in dependency-safe order."""
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    for table in reversed(_TABLES):
        if table.name in existing:
            table.drop(bind=bind)
