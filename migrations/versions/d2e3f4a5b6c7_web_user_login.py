"""web user login

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b6
Create Date: 2026-12-10 13:30:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "d2e3f4a5b6c7"
down_revision: str | None = "c1d2e3f4a5b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("web_users", sa.Column("login", sa.String(length=64), nullable=True))
    op.create_index("ix_web_users_login", "web_users", ["login"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_web_users_login", table_name="web_users")
    op.drop_column("web_users", "login")
