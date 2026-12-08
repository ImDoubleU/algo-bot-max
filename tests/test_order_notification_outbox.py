from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from sqlalchemy import select

from app.models.store import OrderNotification
from app.schemas.miniapp import MiniAppOrderCreate, MiniAppOrderItemCreate
from app.services import max_notifications
from app.services.miniapp import create_miniapp_order
from tests.test_miniapp_store import db_session, seed_linked_student, seed_product  # noqa: F401


async def test_order_notification_is_durable_and_a_failed_attempt_retries(db_session, monkeypatch):
    monkeypatch.setattr(max_notifications, "order_notifications_enabled", lambda: True)
    student = await seed_linked_student(db_session)
    product, _ = await seed_product(db_session, student)
    tenant = "nizhniy-novgorod-partner-a"
    payload = MiniAppOrderCreate(
        tenant_slug=tenant, max_user_id=53364725, student_id=student.id,
        items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
        request_key="test-order-notice-retry",
    )
    first = await create_miniapp_order(db_session, payload=payload, default_tenant_slug=tenant)
    repeated = await create_miniapp_order(db_session, payload=payload, default_tenant_slug=tenant)
    assert first.order.id == repeated.order.id
    notice = (await db_session.scalars(select(OrderNotification))).one()
    assert notice.order_id == first.order.id
    assert notice.attempts == 0

    client = Mock()
    client.send_message.side_effect = [TimeoutError(), None]
    now = datetime.now(UTC) + timedelta(seconds=1)
    assert await max_notifications.deliver_next_order_notification(db_session, client, now=now)
    assert notice.delivered_at is None
    assert notice.attempts == 1
    assert not await max_notifications.deliver_next_order_notification(db_session, client, now=now)

    retry = now + timedelta(minutes=1)
    assert await max_notifications.deliver_next_order_notification(db_session, client, now=retry)
    assert notice.delivered_at is not None
    assert notice.attempts == 2
    assert not await max_notifications.deliver_next_order_notification(db_session, client, now=retry)
    assert client.send_message.call_count == 2
