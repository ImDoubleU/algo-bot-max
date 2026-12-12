"""Honor staff guide dismissals recorded before closing persisted across launches."""

import sqlalchemy as sa

from alembic import op

revision = "20261212_0048"
down_revision = "20261208_0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    accounts = sa.table("max_accounts", sa.column("id"), sa.column("staff_intro_level"))
    audit = sa.table(
        "audit_logs",
        sa.column("actor_account_id"),
        sa.column("action"),
        sa.column("entity_type"),
        sa.column("payload", sa.JSON),
    )
    role_level = sa.case(
        {"teacher": 1, "curator": 2, "admin": 3, "partner_director": 4, "superadmin": 5},
        value=audit.c.payload["staff_role"].as_string(),
        else_=0,
    )
    closed = (
        sa.select(audit.c.actor_account_id, sa.func.max(role_level).label("level"))
        .where(audit.c.action == "staff_intro.dismissed", audit.c.entity_type == "staff_intro")
        .group_by(audit.c.actor_account_id)
        .subquery()
    )
    op.execute(
        accounts.update()
        .where(accounts.c.id == closed.c.actor_account_id, accounts.c.staff_intro_level < closed.c.level)
        .values(staff_intro_level=closed.c.level)
    )


def downgrade() -> None:
    # A previous dismissal and a later acknowledgement can share the same level.
    pass
