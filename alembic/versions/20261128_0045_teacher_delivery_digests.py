"""Persist teacher delivery summaries until the collection window closes."""

import sqlalchemy as sa

from alembic import op

revision = "20261128_0045"
down_revision = "20261115_0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "teacher_delivery_digests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id", sa.Uuid(), sa.ForeignKey("max_accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("order_ids", sa.JSON(), nullable=False),
        sa.Column("send_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_teacher_delivery_digests_account_window", "teacher_delivery_digests",
        ["account_id", "send_after"],
    )
    op.create_index(
        "ix_teacher_delivery_digests_pending", "teacher_delivery_digests",
        ["processed_at", "next_attempt_at"],
    )


def downgrade() -> None:
    op.drop_table("teacher_delivery_digests")
