"""Prefix the existing order sequence with a permanent city code."""

import sqlalchemy as sa

from alembic import op

revision = "20261219_0049"
down_revision = "20261212_0048"
branch_labels = None
depends_on = None


_CODES = {"НИЖНИЙ НОВГОРОД": "101", "КИРОВ": "102", "БОР": "103"}


def _allocate(name: str, used: set[str]) -> str:
    canonical = _CODES.get(" ".join(name.upper().split()))
    if canonical and canonical not in used:
        return canonical
    for code in range(104, 1000):
        if str(code) not in used:
            return str(code)
    raise ValueError("Свободные трёхзначные коды городов для номеров заказов закончились.")


def upgrade() -> None:
    db = op.get_bind()
    # Do not silently renumber a historical receipt shared by two partners.
    conflict = db.execute(sa.text("""
        SELECT t.city_id, o.order_number
        FROM orders o JOIN tenants t ON t.id = o.tenant_id
        GROUP BY t.city_id, o.order_number HAVING COUNT(*) > 1 LIMIT 1
    """)).first()
    if conflict:
        raise RuntimeError(
            f"City {conflict.city_id} has duplicate order number {conflict.order_number}. "
            "Resolve the conflict before upgrading."
        )

    # Allocate all codes before altering the schema, including the capacity check.
    by_slug: dict[str, str] = {}
    cities = db.execute(sa.text("SELECT slug, name FROM cities ORDER BY slug")).all()
    for city in cities:
        by_slug[city.slug] = _allocate(city.name, set(by_slug.values()))
    op.add_column("cities", sa.Column("order_code", sa.String(3), nullable=True))
    for slug, code in by_slug.items():
        db.execute(
            sa.text("UPDATE cities SET order_code = :code WHERE slug = :slug"),
            {"code": code, "slug": slug},
        )
    with op.batch_alter_table("cities") as batch:
        batch.alter_column("order_code", existing_type=sa.String(3), nullable=False)
        batch.create_unique_constraint("uq_cities_order_code", ["order_code"])
        batch.create_check_constraint(
            op.f("ck_cities_order_code_digits"),
            "length(order_code) = 3 AND substr(order_code, 1, 1) BETWEEN '0' AND '9' "
            "AND substr(order_code, 2, 1) BETWEEN '0' AND '9' "
            "AND substr(order_code, 3, 1) BETWEEN '0' AND '9'",
        )

    op.add_column("orders", sa.Column("city_code", sa.String(3), nullable=True))
    op.execute("""
        UPDATE orders SET city_code = (
            SELECT c.order_code FROM tenants t JOIN cities c ON c.id = t.city_id
            WHERE t.id = orders.tenant_id
        )
    """)
    with op.batch_alter_table("orders") as batch:
        batch.alter_column("city_code", existing_type=sa.String(3), nullable=False)
        batch.create_foreign_key(
            "fk_orders_city_code_cities", "cities", ["city_code"], ["order_code"],
        )
        batch.create_unique_constraint(
            "uq_orders_city_code_order_number", ["city_code", "order_number"],
        )


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("uq_orders_city_code_order_number", type_="unique")
        batch.drop_constraint("fk_orders_city_code_cities", type_="foreignkey")
        batch.drop_column("city_code")
    with op.batch_alter_table("cities") as batch:
        batch.drop_constraint(op.f("ck_cities_order_code_digits"), type_="check")
        batch.drop_constraint("uq_cities_order_code", type_="unique")
        batch.drop_column("order_code")
