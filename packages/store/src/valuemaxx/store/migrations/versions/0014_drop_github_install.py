"""Drop the GitHub install table, and collapse the binding's repo columns to `source`.

Revision ID: 0014
Revises: 0013
Create Date: 2026-09-01

The GitHub delivery mechanism is gone (docs/plans/2026-09-01-hosted-eval-sandbox-design.md).
This removes what it left behind.

Written as a FORWARD migration rather than by editing 0011 and deleting 0013, which is
what I tried first and what production correctly refused: a database stamped at 0013
cannot find a revision that no longer exists, and editing an applied migration changes
nothing about a schema that already ran it. Applied history is history.

`repository` / `repository_id` / `default_branch` collapse into one descriptive
`source`: a binding no longer identifies a GitHub repository, and nothing about a run is
authorized by a name anybody could type. Existing rows carry their repository name over,
so a confirmed suite keeps working.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INSTALL = "valuemaxx_github_installed_repo"
_BINDING = "valuemaxx_eval_repo_binding"


def _columns(bind: sa.Connection, table: str) -> set[str]:
    inspector = sa.inspect(bind)
    if table not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    if _INSTALL in sa.inspect(bind).get_table_names():
        op.drop_table(_INSTALL)

    existing = _columns(bind, _BINDING)
    if not existing:
        return
    if "source" not in existing:
        # Nullable first, backfilled, then tightened: a NOT NULL column cannot be added
        # to a table that already has rows without a value for them.
        op.add_column(_BINDING, sa.Column("source", sa.String(), nullable=True))
        if "repository" in existing:
            op.execute(sa.text(f"UPDATE {_BINDING} SET source = repository"))
        else:
            op.execute(sa.text(f"UPDATE {_BINDING} SET source = '' WHERE source IS NULL"))
        with op.batch_alter_table(_BINDING) as batch:
            batch.alter_column("source", nullable=False)
    for column in ("repository", "repository_id", "default_branch"):
        if column in existing:
            with op.batch_alter_table(_BINDING) as batch:
                batch.drop_column(column)


def downgrade() -> None:
    """Deliberately not reversible.

    Recreating the install table would produce an empty one, and splitting `source` back
    into three columns would invent a numeric repository id that was never recorded. A
    downgrade that fabricates data is worse than one that refuses.
    """
    raise NotImplementedError("0014 is not reversible; restore from a backup instead")
