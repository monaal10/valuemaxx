"""valuemaxx_cost_event.experiment / .variant — which arm the gateway actually served.

Revision ID: 0012
Revises: 0011
Create Date: 2026-08-31

Written to be a no-op on a fresh database, like 0002-0011: 0001 builds the whole schema
from the live MetaData, so the columns already exist there.

Purely additive and nullable. Ordinary traffic belongs to no experiment, and an empty
string must not read as one.

These two columns are what makes the false-parity guard possible at all. A runner
reporting its own eval result cannot vouch for itself: a harness whose response cache we
did not know to switch off returns two perfect-looking arms while the candidate model was
never called. Only a count of what the GATEWAY served can catch that, and until now the
variant a span carried was dropped at the cost-event boundary.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_cost_event"
_INDEX = "ix_valuemaxx_cost_event_experiment"


def _columns(bind: sa.Connection) -> set[str]:
    return {c["name"] for c in sa.inspect(bind).get_columns(_TABLE)}


def upgrade() -> None:
    bind = op.get_bind()
    existing = _columns(bind)
    for column in ("experiment", "variant"):
        if column not in existing:
            op.add_column(_TABLE, sa.Column(column, sa.String(), nullable=True))
    indexes = {i["name"] for i in sa.inspect(bind).get_indexes(_TABLE)}
    if _INDEX not in indexes:
        op.create_index(_INDEX, _TABLE, ["tenant_id", "experiment", "variant"])


def downgrade() -> None:
    bind = op.get_bind()
    indexes = {i["name"] for i in sa.inspect(bind).get_indexes(_TABLE)}
    if _INDEX in indexes:
        op.drop_index(_INDEX, table_name=_TABLE)
    existing = _columns(bind)
    for column in ("experiment", "variant"):
        if column in existing:
            op.drop_column(_TABLE, column)
