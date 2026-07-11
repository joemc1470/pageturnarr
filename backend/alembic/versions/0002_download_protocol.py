"""add downloads.protocol

Adds the acquisition-protocol column to the downloads table so torrent
grabs are distinguishable from usenet grabs (drives retry routing). The
column is NOT NULL with a server_default of 'usenet'; existing rows are
backfilled to 'usenet' so the historical (SABnzbd-only) data is correct.

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-11

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Guard against the column already existing. This codebase supports
    # adopting a create_all-built DB by stamping baseline (0001) then
    # upgrading — and a create_all DB built from the current models already
    # carries `protocol`. Re-adding it would raise "duplicate column name".
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("downloads")}
    if "protocol" not in existing:
        with op.batch_alter_table("downloads", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "protocol",
                    sa.String(length=20),
                    server_default="usenet",
                    nullable=False,
                )
            )
    # Belt-and-suspenders backfill (the server_default already fills existing
    # rows during the batch rebuild); make the intent unambiguous.
    op.execute("UPDATE downloads SET protocol = 'usenet' WHERE protocol IS NULL")


def downgrade() -> None:
    with op.batch_alter_table("downloads", schema=None) as batch_op:
        batch_op.drop_column("protocol")
