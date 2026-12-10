"""ai digests and chat conversation state

Revision ID: c1d2e3f4a5b6
Revises: bb85323ca67f
Create Date: 2026-12-10 12:30:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "c1d2e3f4a5b6"
down_revision: str | None = "bb85323ca67f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_digests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("time_local", sa.String(length=5), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("target_chat_id", sa.Integer(), nullable=True),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_run_local_date", sa.String(length=10), nullable=True),
        sa.Column("last_status", sa.String(length=16), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_content", sa.Text(), nullable=True),
        sa.Column("last_message_id", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_chat_id"], ["chats.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_digests")),
        sa.UniqueConstraint("chat_id", "kind", name="uq_ai_digest_chat_kind"),
    )
    op.create_index("ix_ai_digests_due", "ai_digests", ["enabled", "next_run_at"], unique=False)

    op.create_table(
        "ai_chat_states",
        sa.Column("chat_id", sa.Integer(), nullable=False),
        sa.Column("next_proactive_at", sa.DateTime(), nullable=True),
        sa.Column("last_proactive_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("chat_id", name=op.f("pk_ai_chat_states")),
    )


def downgrade() -> None:
    op.drop_table("ai_chat_states")
    op.drop_index("ix_ai_digests_due", table_name="ai_digests")
    op.drop_table("ai_digests")
