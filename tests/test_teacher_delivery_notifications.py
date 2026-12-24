# ruff: noqa: F811
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.models.account import MaxAccount, StaffRoleAssignment
from app.models.enums import OrderStatus, StaffRole
from app.models.store import Order, OrderItem, TeacherDeliveryDigest, Warehouse
from app.models.student import Student
from app.schemas.miniapp import MiniAppOrderActionCreate
from app.services import miniapp
from app.services import teacher_delivery_notifications as notifications
from tests.test_miniapp_store import (
    db_session,  # noqa: F401
    grant_store_admin,
    seed_linked_student,
    seed_product,
)


class FakeMax:
    def __init__(self):
        self.messages = []
        self.fail_once = True

    def send_message(self, **payload):
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("temporary MAX error")
        self.messages.append(payload)


async def test_teacher_delivery_batches_and_retries_from_delivery_stage(db_session, monkeypatch):
    monkeypatch.setenv("MAX_BOT_USERNAME", "test_shop_bot")
    monkeypatch.setenv("MAX_MINIAPP_URL", "https://example.test/miniapp")
    db = db_session
    student = await seed_linked_student(db)
    product, inventory = await seed_product(db, student)
    director = await grant_store_admin(db, tenant_id=student.tenant_id)
    teachers = [
        MaxAccount(max_user_id=1001, display_name="Олейник Дмитрий"),
        MaxAccount(max_user_id=1002, display_name="Попов Иван"),
    ]
    other_students = [
        Student(
            tenant_id=student.tenant_id, student_access_code=f"test-{n}", first_name=name,
            teacher_name=teacher, venue_name=venue,
        )
        for n, (name, teacher, venue) in enumerate([
            ("Борис", student.teacher_name, "Вторая площадка"),
            ("Игорь", teachers[1].display_name, "Третья площадка"),
        ])
    ]
    db.add_all([*teachers, *other_students])
    await db.flush()
    db.add_all([
        StaffRoleAssignment(tenant_id=student.tenant_id, account_id=t.id, role=StaffRole.TEACHER)
        for t in teachers
    ])
    warehouse = await db.get(Warehouse, inventory.warehouse_id)
    warehouse.name = "Склад выдачи со скриншота"
    orders = []
    for number, pupil in enumerate([student, *other_students, student, student], 1):
        order = Order(
            tenant_id=pupil.tenant_id, student_id=pupil.id, order_number=number,
            status=OrderStatus.AWAITING_DELIVERY, total_astrocoins=120 * number,
            teacher_name=pupil.teacher_name, venue_name=pupil.venue_name,
            items=[OrderItem(
                tenant_id=pupil.tenant_id, product_id=product.id, quantity=number,
                unit_price_astrocoins=120, total_price_astrocoins=120 * number,
                warehouse_id=inventory.warehouse_id, is_picked=True,
            )],
        )
        db.add(order)
        orders.append(order)
    # All five synthetic orders below are already picked from this warehouse.
    inventory.available_quantity = inventory.reserved_quantity = sum(
        item.quantity for order in orders for item in order.items
    )
    await db.commit()

    class Clock(datetime):
        current = datetime(2026, 11, 28, 8, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz)

    monkeypatch.setattr(notifications, "datetime", Clock)
    monkeypatch.setattr(notifications, "teacher_delivery_notifications_enabled", lambda: True)
    monkeypatch.setattr(miniapp, "schedule_order_notification", AsyncMock())
    staff_alert = AsyncMock()
    monkeypatch.setattr(miniapp, "schedule_staff_order_notification", staff_alert)
    args = {
        "payload": MiniAppOrderActionCreate(max_user_id=director.max_user_id),
        "default_tenant_slug": "nizhniy-novgorod-partner-a",
    }
    with pytest.raises(miniapp.MiniAppStoreError, match="после доставки"):
        await miniapp.transfer_miniapp_order_to_teacher(db, order_id=orders[0].id, **args)
    assert await db.scalar(select(TeacherDeliveryDigest)) is None

    await miniapp.mark_miniapp_order_delivered_to_venue(db, order_id=orders[0].id, **args)
    first_due = Clock.current + timedelta(minutes=30)
    Clock.current += timedelta(minutes=10)
    for order in orders[1:4]:
        await miniapp.mark_miniapp_order_delivered_to_venue(db, order_id=order.id, **args)
    await miniapp.transfer_miniapp_order_to_teacher(db, order_id=orders[0].id, **args)
    assert staff_alert.await_args.kwargs["exclude_user_id"] == teachers[0].max_user_id
    assert staff_alert.await_args_list[0].kwargs["exclude_user_id"] == teachers[0].max_user_id

    # Cancelled orders are filtered when the message is prepared.
    orders[3].status = OrderStatus.CANCELLED
    await db.commit()
    client = FakeMax()
    assert not await notifications.deliver_next_teacher_digest(
        db, client, now=first_due - timedelta(seconds=1),
    )

    Clock.current = first_due
    await miniapp.mark_miniapp_order_delivered_to_venue(db, order_id=orders[4].id, **args)
    assert await notifications.deliver_next_teacher_digest(db, client)
    assert not client.messages
    assert not await notifications.deliver_next_teacher_digest(db, client)
    Clock.current += timedelta(seconds=21)
    assert await notifications.deliver_next_teacher_digest(db, client)
    assert not await notifications.deliver_next_teacher_digest(db, client)
    assert len(client.messages) == 1
    message = client.messages[0]
    assert message["user_id"] == teachers[0].max_user_id
    [[button]] = message["attachments"][0]["payload"]["buttons"]
    assert button["type"] == "open_app"
    assert button["payload"] == "orders_to_issue"
    assert f"{student.display_name} — Союзный 45 — {product.name} × 1" in message["text"]
    assert f"Борис — Вторая площадка — {product.name} × 2" in message["text"]
    assert all(part not in message["text"] for part in ("Склад", "Забрать", "Игорь", "× 4", "× 5"))

    Clock.current = first_due + timedelta(minutes=10)
    assert await notifications.deliver_next_teacher_digest(db, client)
    assert client.messages[-1]["user_id"] == teachers[1].max_user_id
    button = client.messages[-1]["attachments"][0]["payload"]["buttons"][0][0]
    assert button["payload"] == f"order_{orders[2].id}"
    assert "Игорь" in client.messages[-1]["text"]
    Clock.current = first_due + timedelta(minutes=30)
    assert await notifications.deliver_next_teacher_digest(db, client)
    assert client.messages[-1]["user_id"] == teachers[0].max_user_id
    assert "× 5" in client.messages[-1]["text"]
    assert not await notifications.deliver_next_teacher_digest(db, client)
