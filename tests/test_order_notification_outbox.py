from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from sqlalchemy import select

from app.models.account import MaxAccount
from app.models.enums import ProductFulfillmentType, StudentAccessRole
from app.models.store import OrderNotification, Product
from app.models.student import StudentAccessLink
from app.schemas.miniapp import MiniAppOrderCreate, MiniAppOrderItemCreate
from app.services import max_notifications
from app.services.miniapp import create_miniapp_order
from tests.test_miniapp_store import db_session as _db_session
from tests.test_miniapp_store import digital_issuer, seed_linked_student, seed_product

db_session = _db_session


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
    assert not await max_notifications.deliver_next_order_notification(
        db_session, client, now=retry,
    )
    assert client.send_message.call_count == 2


async def test_staff_get_compact_new_order_and_family_keeps_its_notice(db_session, monkeypatch):
    monkeypatch.setenv("MAX_BOT_USERNAME", "test_shop_bot")
    monkeypatch.setenv("MAX_MINIAPP_URL", "https://example.test/miniapp")
    monkeypatch.setattr(max_notifications, "order_notifications_enabled", lambda: True)
    student = await seed_linked_student(db_session)
    director = await digital_issuer(db_session, student)
    product, _ = await seed_product(db_session, student)
    parent = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    parent.display_name = "Васильева\n Елена"
    await db_session.commit()
    tenant = "nizhniy-novgorod-partner-a"
    created = await create_miniapp_order(db_session, payload=MiniAppOrderCreate(
        tenant_slug=tenant, max_user_id=parent.max_user_id, student_id=student.id,
        items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
    ), default_tenant_slug=tenant)

    client = Mock()
    now = datetime.now(UTC) + timedelta(seconds=1)
    assert await max_notifications.deliver_next_order_notification(db_session, client, now=now)
    assert await max_notifications.deliver_next_order_notification(db_session, client, now=now)
    assert not await max_notifications.deliver_next_order_notification(db_session, client, now=now)
    messages = {
        call.kwargs["user_id"]: call.kwargs["text"] for call in client.send_message.call_args_list
    }
    for call in client.send_message.call_args_list:
        [[button]] = call.kwargs["attachments"][0]["payload"]["buttons"]
        assert button["type"] == "open_app" and button["payload"] == f"order_{created.order.id}"
    assert messages[director.max_user_id] == (
        f"Новый заказ №{created.order.public_number}\n\n"
        "Заказал (родитель): Васильева Елена, ученик — Васильева Алиса\n"
        "Товар: Ручка металл с лого"
    )
    assert messages[parent.max_user_id] == (
        f"Заказ №{created.order.public_number}: Зарезервирован\n\n"
        "Ученик: Васильева Алиса\nСумма: 120 AC\nБаланс: 880 AC"
    )


async def test_student_order_lists_products_without_account_details(db_session, monkeypatch):
    monkeypatch.setattr(max_notifications, "order_notifications_enabled", lambda: True)
    student = await seed_linked_student(db_session)
    await digital_issuer(db_session, student)
    child = MaxAccount(max_user_id=9904, display_name="Псевдоним в MAX")
    db_session.add(child)
    await db_session.flush()
    db_session.add(StudentAccessLink(
        tenant_id=student.tenant_id, account_id=child.id, student_id=student.id,
        role=StudentAccessRole.STUDENT,
    ))
    card, top_up = [
        Product(tenant_id=student.tenant_id, sku=sku, name=name, price_astrocoins=100,
                fulfillment_type=ProductFulfillmentType.DIGITAL_MANUAL, recipient_field=field)
        for sku, name, field in [("CARD", "Карта", None), ("GAME", "Пополнение", "steam_login")]
    ]
    db_session.add_all([card, top_up])
    await db_session.commit()
    tenant = "nizhniy-novgorod-partner-a"
    created = await create_miniapp_order(db_session, payload=MiniAppOrderCreate(
        tenant_slug=tenant, max_user_id=child.max_user_id, student_id=student.id,
        items=[
            MiniAppOrderItemCreate(product_id=card.id, quantity=1),
            MiniAppOrderItemCreate(product_id=card.id, quantity=1),
            MiniAppOrderItemCreate(product_id=top_up.id, quantity=1, recipient_value="player_one"),
        ],
    ), default_tenant_slug=tenant)
    notice = (await db_session.scalars(select(OrderNotification).where(
        OrderNotification.event_key == "orders.created",
    ))).one()
    assert notice.message == (
        f"Новый заказ №{created.order.public_number}\n\n"
        "Заказал (ученик): Васильева Алиса\n"
        "Товары: Карта × 2, Пополнение"
    )


def test_unnamed_parent_and_large_cart_fit_one_staff_message():
    facts = max_notifications.new_order_staff_facts(
        buyer_role=StudentAccessRole.PARENT,
        buyer_name=None,
        student_name="Васильева Алиса",
        items=[(f"{i:02} " + "А" * 197, 20) for i in range(20)],
    )
    text = max_notifications._notification_text("Новый заказ №27", facts=facts)
    assert text.startswith("Новый заказ №27\n\nЗаказал (родитель): ученик — Васильева Алиса\n")
    assert len(text) <= 4000
    assert text.count("× 20") == 20
