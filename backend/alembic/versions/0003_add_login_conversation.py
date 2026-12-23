"""bind a fresh conversation to each login session

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "refresh_tokens",
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_refresh_tokens_conversation",
        "refresh_tokens",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_refresh_tokens_conversation", "refresh_tokens", type_="foreignkey"
    )
    op.drop_column("refresh_tokens", "conversation_id")
