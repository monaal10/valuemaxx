"""Immutable first campaign receipt per tenant; no personal data or signup claim."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the receipt table without changing authentication or existing data."""
    if "valuemaxx_acquisition" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "valuemaxx_acquisition",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("campaign", sa.String(64), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_valuemaxx_acquisition_tenant", "valuemaxx_acquisition", ["tenant_id"])


def downgrade() -> None:
    """Remove this table only; doing so discards recorded campaign provenance."""
    op.drop_index("ix_valuemaxx_acquisition_tenant", table_name="valuemaxx_acquisition")
    op.drop_table("valuemaxx_acquisition")
