"""Queue customer and staff order notifications in the order transaction."""

import sqlalchemy as sa

from alembic import op

revision = "20261208_0047"
down_revision = "20261206_0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "order_notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_status", sa.String(32), nullable=False),
        sa.Column("event_key", sa.String(64), nullable=False, server_default="customer"),
        sa.Column("max_user_id", sa.BigInteger(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("button_label", sa.String(80), nullable=False),
        sa.Column("attachment", sa.JSON()),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(120)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("order_id", "order_status", "event_key", "max_user_id"),
    )
    op.create_index(
        "ix_order_notifications_pending", "order_notifications", ["processed_at", "next_attempt_at"],
    )


def downgrade() -> None:
    op.drop_table("order_notifications")
