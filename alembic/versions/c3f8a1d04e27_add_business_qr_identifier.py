"""add business qr identifier

Revision ID: c3f8a1d04e27
Revises: b7c4e2a91f03
Create Date: 2027-01-02 18:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c3f8a1d04e27"
down_revision: Union[str, Sequence[str], None] = "b7c4e2a91f03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("qr_identifier", sa.String(length=32), nullable=True))
    op.create_index("ix_businesses_qr_identifier", "businesses", ["qr_identifier"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_businesses_qr_identifier", table_name="businesses")
    op.drop_column("businesses", "qr_identifier")
