from app.models.enums import OrderStatus
from app.models.store import Order
from app.services.order_teacher_sync import sync_order_teachers, sync_orders_for_student_teacher
from tests.test_miniapp_store import db_session, seed_linked_student


async def test_selected_public_orders_follow_the_current_student_teacher(db_session):
    student = await seed_linked_student(db_session)
    student.teacher_name = "Старый преподаватель"
    order = Order(
        tenant_id=student.tenant_id,
        student_id=student.id,
        city_code="101",
        order_number=14,
        status=OrderStatus.CREATED,
        total_astrocoins=100,
        teacher_name="Старый преподаватель",
    )
    db_session.add(order)
    await db_session.commit()

    student.teacher_name = "Новый преподаватель"
    result = await sync_order_teachers(
        db_session,
        public_numbers=["№ 1010014"],
    )

    assert result.changed == ["1010014"]
    assert result.missing == []
    await db_session.refresh(order)
    assert order.teacher_name == "Новый преподаватель"


async def test_teacher_assignment_update_repairs_all_student_orders(db_session):
    student = await seed_linked_student(db_session)
    student.teacher_name = "Старый преподаватель"
    orders = [
        Order(
            tenant_id=student.tenant_id,
            student_id=student.id,
            city_code="101",
            order_number=number,
            status=OrderStatus.CREATED,
            total_astrocoins=100,
            teacher_name="Старый преподаватель",
        )
        for number in (13, 15, 23)
    ]
    orders.append(
        Order(
            tenant_id=student.tenant_id,
            student_id=student.id,
            city_code="101",
            order_number=24,
            status=OrderStatus.CREATED,
            total_astrocoins=100,
        )
    )
    db_session.add_all(orders)
    await db_session.commit()

    student.teacher_name = "Новый преподаватель"
    changed = await sync_orders_for_student_teacher(db_session, student=student)
    await db_session.commit()
    for order in orders:
        await db_session.refresh(order)

    assert changed == 4
    assert {order.teacher_name for order in orders} == {"Новый преподаватель"}
