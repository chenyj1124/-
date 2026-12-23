"""add search status and notice to messages

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("search_status", sa.String(length=30), nullable=True))
    op.add_column("messages", sa.Column("search_notice", mysql.TEXT(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "search_notice")
    op.drop_column("messages", "search_status")
