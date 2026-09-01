"""The uploaded eval suite a call site runs from: its sprite and pinned checkpoint.

Revision ID: 0015
Revises: 0014
Create Date: 2026-09-01

Adds the table the hosted-sandbox path writes on upload and the control loop reads
before it schedules an eval arm. Until now an upload produced a loaded sprite and a
checkpoint that nothing recorded, so the suite existed and nothing could find it.

One row per call site, matching `valuemaxx_eval_repo_binding`: "which suite runs for
this call site" must have exactly one answer, and an upload replaces rather than
appends. A superseded checkpoint is a filesystem we will never restore again, so
keeping it would only make that question ambiguous.

`allowed_hosts` is stored rather than recomputed from the tier. What a run was
permitted to reach is a fact about that run, and re-deriving it later from whatever
`gateway_only` happens to mean then would quietly rewrite history.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa
from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "valuemaxx_eval_artifact"


def upgrade() -> None:
    bind = op.get_bind()
    if _TABLE in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        _TABLE,
        sa.Column("call_site_id", sa.String(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("sprite", sa.String(), nullable=False),
        sa.Column("checkpoint", sa.String(), nullable=False),
        sa.Column("egress", sa.String(), nullable=False),
        sa.Column("allowed_hosts", sa.JSON(), nullable=False),
        sa.Column("spec", sa.JSON(), nullable=False),
        sa.Column("built_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(f"ix_{_TABLE}_tenant", _TABLE, ["tenant_id"])


def downgrade() -> None:
    """Reversible: the table is new, so dropping it loses only uploaded artifacts.

    That is a real loss — the sprites themselves survive, but nothing would know which
    checkpoint belonged to which call site, and every suite would need re-uploading.
    It is honest rather than destructive-by-surprise, which 0014 could not manage.
    """
    op.drop_index(f"ix_{_TABLE}_tenant", table_name=_TABLE)
    op.drop_table(_TABLE)
