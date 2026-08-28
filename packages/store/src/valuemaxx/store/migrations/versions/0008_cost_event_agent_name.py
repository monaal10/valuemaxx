"""valuemaxx_cost_event.agent_name — the agent that made THIS attempt.

Revision ID: 0008
Revises: 0007
Create Date: 2026-08-28

Additive and nullable, so every existing row stays valid and no backfill is owed.

Why the column exists: the agent was recorded only on the run, and every span
upserts that row, so a run whose spans carry different agents keeps whichever wrote
last. A unit of work spanning two agents therefore reported ALL of its spend under
one arbitrary label — a form conversation's cost appearing under the capture step
that followed it, or the reverse, depending on arrival order. Nothing surfaced the
overwrite; the label just quietly became a coin flip.

Historical rows keep NULL and continue to resolve through the run's agent, so the
grouping degrades to exactly its old behaviour for anything captured before this.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_cost_event"
_COLUMN = "agent_name"


def _has_column(bind: sa.Connection) -> bool:
    inspector = sa.inspect(bind)
    if _TABLE not in inspector.get_table_names():
        return False
    return any(column["name"] == _COLUMN for column in inspector.get_columns(_TABLE))


def upgrade() -> None:
    bind = op.get_bind()
    if _has_column(bind):
        return
    op.add_column(_TABLE, sa.Column(_COLUMN, sa.String(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    if not _has_column(bind):
        return
    op.drop_column(_TABLE, _COLUMN)
