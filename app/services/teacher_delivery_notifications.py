import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.bot.keyboards import build_miniapp_url, inline_keyboard_with_main_menu, miniapp_button
from app.bot.max_client import MaxApiClient
from app.core.config import get_settings, is_placeholder
from app.models.account import MaxAccount, StaffRoleAssignment
from app.models.enums import AssignmentStatus, OrderStatus, StaffRole
from app.models.store import Order, OrderItem, TeacherDeliveryDigest
from app.models.student import Student
from app.services.staff import normalize_staff_name, staff_names_match, teacher_staff_name

logger = logging.getLogger(__name__)
DELIVERY_WINDOW = timedelta(minutes=30)
MAX_TEXT_LENGTH = 4000


def teacher_delivery_notifications_enabled() -> bool:
    settings = get_settings()
    return settings.max_order_notifications_enabled and not is_placeholder(settings.max_bot_token)


async def teacher_order_recipient(
    db: AsyncSession, order: Order, student: Student
) -> MaxAccount | None:
    teacher_name = (order.teacher_name or student.teacher_name or "").strip()
    if not teacher_name or not teacher_delivery_notifications_enabled():
        return None

    accounts = (
        await db.scalars(
            select(MaxAccount)
            .join(StaffRoleAssignment, StaffRoleAssignment.account_id == MaxAccount.id)
            .where(
                StaffRoleAssignment.tenant_id == order.tenant_id,
                StaffRoleAssignment.role == StaffRole.TEACHER,
                StaffRoleAssignment.status == AssignmentStatus.ACTIVE,
            )
        )
    ).unique()
    matches = [a for a in accounts if staff_names_match(teacher_staff_name(a), teacher_name)]
    normalized = sorted(normalize_staff_name(teacher_name).split())
    exact = [
        account for account in matches
        if sorted(normalize_staff_name(teacher_staff_name(account)).split()) == normalized
    ]
    recipients = exact or matches
    if len(recipients) == 1:
        return recipients[0]
    if recipients:
        logger.warning("Ambiguous teacher delivery recipient order=%s", order.id)
    return None


async def queue_teacher_delivery(db: AsyncSession, order: Order, teacher: MaxAccount) -> None:
    # Serialize concurrent deliveries to the same teacher, including the first order in a window.
    await db.execute(
        select(MaxAccount.id).where(MaxAccount.id == teacher.id).with_for_update(key_share=True)
    )
    now = datetime.now(UTC)
    digest = await db.scalar(
        select(TeacherDeliveryDigest)
        .where(
            TeacherDeliveryDigest.account_id == teacher.id,
            TeacherDeliveryDigest.send_after > now,
            TeacherDeliveryDigest.processed_at.is_(None),
        )
        .order_by(TeacherDeliveryDigest.send_after)
        .limit(1)
        .with_for_update()
    )
    order_id = str(order.id)
    if digest is None:
        send_after = now + DELIVERY_WINDOW
        db.add(
            TeacherDeliveryDigest(
                account_id=teacher.id, order_ids=[order_id],
                send_after=send_after, next_attempt_at=send_after,
            )
        )
    elif order_id not in digest.order_ids:
        digest.order_ids = [*digest.order_ids, order_id]


def _order_line(order: Order, student: Student) -> str:
    quantities: dict[str, int] = {}
    for item in order.items:
        name = item.product.name if item.product else "Товар"
        quantities[name] = quantities.get(name, 0) + item.quantity
    contents = "; ".join(f"{name} × {quantity}" for name, quantity in sorted(quantities.items()))
    venue = order.venue_name or student.venue_name or "Площадка не указана"
    return f"{student.display_name} — {venue} — {contents or 'Нет позиций'}"


async def deliver_next_teacher_digest(
    db: AsyncSession, client: MaxApiClient, *, now: datetime | None = None
) -> bool:
    now = now or datetime.now(UTC)
    digest = await db.scalar(
        select(TeacherDeliveryDigest)
        .where(
            TeacherDeliveryDigest.processed_at.is_(None),
            TeacherDeliveryDigest.next_attempt_at <= now,
        )
        .order_by(TeacherDeliveryDigest.next_attempt_at, TeacherDeliveryDigest.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if digest is None:
        return False

    teacher = await db.get(MaxAccount, digest.account_id)
    rows = (
        await db.execute(
            select(Order, Student)
            .join(Student, Student.id == Order.student_id)
            .join(StaffRoleAssignment, StaffRoleAssignment.tenant_id == Order.tenant_id)
            .where(
                StaffRoleAssignment.account_id == digest.account_id,
                StaffRoleAssignment.role == StaffRole.TEACHER,
                StaffRoleAssignment.status == AssignmentStatus.ACTIVE,
                Order.id.in_(UUID(order_id) for order_id in digest.order_ids),
                Order.status.in_(
                    {OrderStatus.DELIVERED_TO_VENUE, OrderStatus.TRANSFERRED_TO_TEACHER}
                ),
            )
            .options(selectinload(Order.items).selectinload(OrderItem.product))
        )
    ).all()
    teacher_name = teacher_staff_name(teacher) if teacher else None
    lines = {
        str(order.id): _order_line(order, student)
        for order, student in rows
        if staff_names_match(teacher_name, order.teacher_name or student.teacher_name)
    }
    if not lines or teacher is None:
        digest.processed_at = now
        await db.commit()
        return True

    title = "На площадку доставлены заказы"
    text = title + "\n\n" + "\n\n".join(lines[i] for i in digest.order_ids if i in lines)
    miniapp_url = build_miniapp_url(user_id=teacher.max_user_id, view="orders")
    launch_payload = f"order_{next(iter(lines))}" if len(lines) == 1 else "orders_to_issue"
    buttons = (
        [[miniapp_button("Открыть заказы", miniapp_url, payload=launch_payload)]]
        if miniapp_url else []
    )
    attachments = inline_keyboard_with_main_menu(buttons)
    digest.attempts += 1
    try:
        if len(text) > MAX_TEXT_LENGTH:
            token = await asyncio.to_thread(
                client.upload_file, filename="Доставленные заказы.txt",
                content=text.encode("utf-8"), media_type="text/plain; charset=utf-8",
            )
            attachments.insert(0, {"type": "file", "payload": {"token": token}})
            # MAX processes uploaded attachments asynchronously.
            await asyncio.sleep(min(digest.attempts, 5))
            text = f"{title} ({len(lines)}). Список во вложении."
        await asyncio.to_thread(
            client.send_message, user_id=teacher.max_user_id, text=text, attachments=attachments,
        )
    except Exception as exc:
        delay = min(1800, 10 * 2 ** min(digest.attempts, 8))
        digest.next_attempt_at = now + timedelta(seconds=delay)
        logger.warning(
            "Teacher delivery digest retry digest=%s error=%s", digest.id, type(exc).__name__,
        )
    else:
        digest.processed_at = now
        logger.info("Teacher delivery digest sent digest=%s orders=%s", digest.id, len(lines))
    await db.commit()
    return True


async def teacher_delivery_notification_loop() -> None:
    from app.db.session import AsyncSessionLocal

    settings = get_settings()
    client = MaxApiClient(
        settings.max_bot_token or "", settings.max_api_base,
        timeout_seconds=settings.max_api_timeout_seconds,
    )
    logger.info("Teacher delivery digest worker started")
    while True:
        handled = False
        try:
            async with AsyncSessionLocal() as db:
                handled = await deliver_next_teacher_digest(db, client)
        except Exception:
            logger.exception("Teacher delivery digest worker failed")
        await asyncio.sleep(0.5 if handled else 5)
