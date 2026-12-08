"""Remember the highest staff role already introduced to each account."""

import sqlalchemy as sa

from alembic import op

revision = "20261206_0046"
down_revision = "20261128_0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "max_accounts",
        sa.Column("staff_intro_level", sa.SmallInteger(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("max_accounts", "staff_intro_level")
