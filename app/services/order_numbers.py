from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.store import Order
from app.models.tenant import City


async def next_city_order_number(db: AsyncSession, city_id: UUID) -> tuple[str, int]:
    """Reserve the city's next ordinal until the caller inserts the order and commits."""
    # Two partners can share one city. A lock on a tenant alone cannot serialize them.
    code = (await db.execute(
        select(City.order_code).where(City.id == city_id).with_for_update()
    )).scalar_one()
    last = await db.scalar(select(func.max(Order.order_number)).where(Order.city_code == code))
    return code, (last or 0) + 1
