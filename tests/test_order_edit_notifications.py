from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from app.models.account import MaxAccount, StaffRoleAssignment
from app.models.enums import OrderStatus, StaffRole, StudentAccessRole, StudentAccessStatus
from app.models.store import Order, OrderItem, OrderNotification, Product, TeacherDeliveryDigest
from app.models.student import StudentAccessLink
from app.models.tenant import Tenant
from app.services import max_notifications as notices
from app.services import teacher_delivery_notifications as deliveries
from tests.test_miniapp_store import db_session as _db_session
from tests.test_miniapp_store import seed_linked_student, seed_product

db_session = _db_session


@pytest.fixture
async def setup_order(db_session, monkeypatch):
    monkeypatch.setenv("MAX_BOT_USERNAME", "test_shop_bot")
    monkeypatch.setenv("MAX_MINIAPP_URL", "https://example.test/miniapp")
    monkeypatch.setattr(notices, "order_notifications_enabled", lambda: True)
    db = db_session
    student = await seed_linked_student(db)
    tenant = await db.get(Tenant, student.tenant_id)
    pen, _ = await seed_product(db, student)
    bracelet = Product(tenant_id=tenant.id, sku="B", name="Браслет", price_astrocoins=100)
    teacher = MaxAccount(max_user_id=9011, display_name="Олейник Дмитрий")
    child = MaxAccount(max_user_id=9012, display_name="Алиса")
    admin = MaxAccount(max_user_id=9013, display_name="Администратор")
    db.add_all([teacher, child, admin, bracelet])
    await db.flush()
    db.add_all([
        StaffRoleAssignment(tenant_id=tenant.id, account_id=teacher.id, role=StaffRole.TEACHER),
        StaffRoleAssignment(tenant_id=tenant.id, account_id=admin.id, role=StaffRole.ADMIN),
        StudentAccessLink(
            tenant_id=tenant.id, student_id=student.id, account_id=child.id,
            role=StudentAccessRole.STUDENT,
        ),
    ])
    orders = [
        Order(
            tenant_id=tenant.id, student_id=student.id, order_number=n,
            status=OrderStatus.AWAITING_DELIVERY, total_astrocoins=120 * n,
            items=[OrderItem(
                tenant_id=tenant.id, product=pen, quantity=n,
                unit_price_astrocoins=120, total_price_astrocoins=120 * n,
            )],
        )
        for n in (1, 2)
    ]
    db.add_all(orders)
    await db.commit()
    return dict(order=orders[0], tenant=tenant, student=student), teacher, bracelet, orders[1]


async def _send_outbox(db):
    client = Mock()
    now = datetime.now(UTC) + timedelta(seconds=2)
    while await notices.deliver_next_order_notification(db, client, now=now):
        pass
    return [call.kwargs for call in client.send_message.call_args_list]


async def test_family_notified_once_and_teacher_sees_new_contents(db_session, setup_order):
    args, teacher, bracelet, other = setup_order
    order = args["order"]
    await notices.schedule_order_notification(db_session, **args)
    order.total_astrocoins = 100
    order.items[0].product_id = bracelet.id
    order.items[0].unit_price_astrocoins = order.items[0].total_price_astrocoins = 100
    await db_session.flush()
    for _ in range(2):
        await notices.schedule_order_edit_notification(
            db_session, **args, change_id="a" * 32, description="Ручка → Браслет, 1 шт.",
            refund=20, notify_family=True,
        )
    await db_session.commit()
    assert await db_session.scalar(select(TeacherDeliveryDigest)) is None
    messages = await _send_outbox(db_session)
    assert sorted(m["user_id"] for m in messages) == [9012, 53364725]
    for message in messages:
        text = message["text"]
        assert f"№{order.public_number}" in text
        assert "120 AC" not in text
        assert "Ручка → Браслет, 1 шт." in text and "вернули 20 AC" in text
        [[button]] = message["attachments"][0]["payload"]["buttons"]
        assert button["payload"] == f"order_{order.id}"

    for current in (order, other):
        current.items[0].is_picked = True
        current.status = OrderStatus.DELIVERED_TO_VENUE
        await deliveries.queue_teacher_delivery(db_session, current, teacher)
    await db_session.commit()
    client = Mock()
    due = datetime.now(UTC) + timedelta(hours=1)
    assert await deliveries.deliver_next_teacher_digest(db_session, client, now=due)
    assert not await deliveries.deliver_next_teacher_digest(db_session, client, now=due)
    client.send_message.assert_called_once()
    message = client.send_message.call_args.kwargs
    assert message["user_id"] == teacher.max_user_id
    assert "Браслет × 1" in message["text"]
    assert "Ручка металл с лого × 2" in message["text"]
    assert "Ручка металл с лого × 1" not in message["text"]


async def test_edit_survives_next_stage_but_respects_revoked_access(db_session, setup_order):
    args, _, _, _ = setup_order
    order = args["order"]
    for i, (description, refund) in enumerate([("Замена, 1 шт.", 0), ("Убрали браслет", 100)]):
        await notices.schedule_order_edit_notification(
            db_session, **args, change_id=str(i), description=description,
            refund=refund, notify_family=True,
        )
    order.status = OrderStatus.TRANSFERRED_TO_TEACHER
    child = await db_session.scalar(select(StudentAccessLink).where(
        StudentAccessLink.role == StudentAccessRole.STUDENT,
    ))
    child.status = StudentAccessStatus.REVOKED
    await db_session.commit()
    messages = await _send_outbox(db_session)
    assert [m["user_id"] for m in messages] == [53364725, 53364725]
    text = "\n".join(m["text"] for m in messages)
    assert "Доплата не нужна" in text and "вернули 100 AC" in text
    assert "На площадке" not in text


async def test_cancel_last_item_once(db_session, setup_order):
    args, _, _, _ = setup_order
    order = args["order"]
    await notices.schedule_order_notification(db_session, **args)
    order.status = OrderStatus.CANCELLED
    await notices.schedule_order_edit_notification(
        db_session, **args, change_id="last", description="Убрали ручку, 1 шт.",
        refund=120, notify_family=True,
    )
    await notices.schedule_order_notification(db_session, **args)
    await db_session.commit()
    messages = await _send_outbox(db_session)
    assert sorted(m["user_id"] for m in messages) == [9012, 53364725]
    assert all("отменён" in m["text"] and "вернули 120 AC" in m["text"] for m in messages)
    assert await db_session.scalar(select(TeacherDeliveryDigest)) is None


async def test_warehouse_change_is_silent(db_session, setup_order):
    args, _, _, _ = setup_order
    await notices.schedule_order_edit_notification(
        db_session, **args, change_id="move", description="Смена склада",
        refund=0, notify_family=False,
    )
    await db_session.commit()
    assert await db_session.scalar(select(OrderNotification)) is None
    assert await db_session.scalar(select(TeacherDeliveryDigest)) is None
