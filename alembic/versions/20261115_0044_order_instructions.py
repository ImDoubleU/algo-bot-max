"""Keep private instruction files attached to digital order delivery."""

import sqlalchemy as sa

from alembic import op

revision = "20261115_0044"
down_revision = "20261110_0043"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "order_instructions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        sa.Column("filename", sa.String(160), nullable=False),
        sa.Column("media_type", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("max_file_token", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_order_instructions_tenant_id", "order_instructions", ["tenant_id"])


def downgrade():
    op.drop_index("ix_order_instructions_tenant_id", table_name="order_instructions")
    op.drop_table("order_instructions")
