from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards import build_miniapp_url, miniapp_keyboard
from app.bot.max_client import MaxApiClient
from app.core.config import get_settings, is_placeholder
from app.models.account import MaxAccount
from app.models.audit import AuditLog
from app.models.enums import OrderStatus, StudentAccessRole, StudentAccessStatus
from app.models.store import Order, OrderNotification, Product, WarehouseInventory
from app.models.student import Student, StudentAccessLink
from app.models.tenant import Tenant
from app.services.staff_notifications import staff_notification_user_ids
from app.services.student_access_policy import student_access_window

logger = logging.getLogger(__name__)
_background_tasks: set[asyncio.Task[None]] = set()
_CUSTOMER_EDIT = "customer.edit."


def _order_status_text(status: OrderStatus) -> str:
    return {
        OrderStatus.CREATED: "Заказ оформлен",
        OrderStatus.RESERVED: "Зарезервирован",
        OrderStatus.AWAITING_DELIVERY: "Ожидает доставки",
        OrderStatus.DELIVERED_TO_VENUE: "На площадке",
        OrderStatus.TRANSFERRED_TO_TEACHER: "У преподавателя",
        OrderStatus.CANCELLED: "Заказ отменён",
        OrderStatus.ISSUED_TO_STUDENT: "Заказ передан ученику",
        OrderStatus.RETURNED: "Возврат оформлен",
    }.get(status, status.value)


def _notification_text(
    title: str,
    *,
    facts: list[tuple[str, str]],
    message: str | None = None,
) -> str:
    lines = [title]
    if message:
        lines.extend(["", message])
    if facts:
        lines.append("")
        lines.extend(f"{label}: {value}" for label, value in facts if value)
    return "\n".join(lines)


def _order_message(
    *,
    order: Order,
    student: Student,
    balance_after: int | None,
    issued_codes: list[str] | None = None,
) -> str:
    is_digital_delivery = order.status == OrderStatus.ISSUED_TO_STUDENT and bool(issued_codes)
    is_account_delivery = order.status == OrderStatus.ISSUED_TO_STUDENT and any(
        item.recipient_field for item in order.__dict__.get("items", [])
    )
    title = (
        f"Заказ №{order.public_number} выполнен"
        if is_account_delivery else
        f"Заказ №{order.public_number}: цифровой товар готов"
        if is_digital_delivery
        else f"Заказ №{order.public_number}: {_order_status_text(order.status)}"
    )
    message = None
    if order.status == OrderStatus.CREATED:
        message = "Заказ принят в работу. О готовности сообщим отдельным уведомлением."
    if order.status == OrderStatus.CANCELLED:
        message = "Астрокоины вернулись на баланс."
    if order.status == OrderStatus.AWAITING_DELIVERY:
        message = "Склад выбран. Заказ собирают и доставят на площадку."
    if order.status == OrderStatus.DELIVERED_TO_VENUE:
        message = "Заказ уже на площадке. Следующий этап — передача преподавателю."
    if order.status == OrderStatus.TRANSFERRED_TO_TEACHER:
        message = "Преподаватель получил заказ. Его можно забрать на занятии."
    if is_digital_delivery:
        message = (
            "Код находится в приложении. Откройте раздел «Заказы», выберите "
            "«Выполнены» и нажмите на заказ."
        )
    elif is_account_delivery:
        message = "Заказ выполнен по указанным вами данным. Подробности — в карточке заказа."
    facts = [
        ("Ученик", student.display_name),
        ("Сумма", f"{order.total_astrocoins} AC"),
    ]
    if order.status == OrderStatus.CANCELLED and order.cancellation_reason:
        facts.append(("Причина", order.cancellation_reason))
    if balance_after is not None:
        facts.append(("Баланс", f"{balance_after} AC"))
    return _notification_text(title, facts=facts, message=message)


async def _recipient_user_ids(
    db: AsyncSession,
    *,
    tenant: Tenant,
    student: Student,
) -> set[int]:
    if not student_access_window(student, tenant).allowed:
        return set()
    account_ids = set(
        (
            await db.scalars(
                select(StudentAccessLink.account_id).where(
                    StudentAccessLink.tenant_id == tenant.id,
                    StudentAccessLink.student_id == student.id,
                    StudentAccessLink.status == StudentAccessStatus.ACTIVE,
                )
            )
        ).all()
    )
    if not account_ids:
        return set()
    return set(
        (
            await db.scalars(select(MaxAccount.max_user_id).where(MaxAccount.id.in_(account_ids)))
        ).all()
    )



async def _tenant_customer_user_ids(db: AsyncSession, *, tenant_id: UUID) -> set[int]:
    tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if tenant is None:
        return set()
    rows = (
        await db.execute(
            select(MaxAccount.max_user_id, Student)
            .join(StudentAccessLink, StudentAccessLink.account_id == MaxAccount.id)
            .join(Student, Student.id == StudentAccessLink.student_id)
            .where(
                StudentAccessLink.tenant_id == tenant_id,
                StudentAccessLink.status == StudentAccessStatus.ACTIVE,
                Student.tenant_id == tenant_id,
            )
        )
    ).all()
    return {
        max_user_id
        for max_user_id, student in rows
        if student_access_window(student, tenant).allowed
    }


def _schedule_direct_notification(
    *,
    user_ids: set[int],
    tenant_slug: str,
    text: str,
    view: str,
    button_label: str,
    product_id: str | None = None,
    image_url: str | None = None,
    launch_payload: str | None = None,
) -> None:
    if not user_ids:
        return

    async def deliver() -> None:
        settings = get_settings()
        client = MaxApiClient(
            settings.max_bot_token or "",
            settings.max_api_base,
            timeout_seconds=settings.max_api_timeout_seconds,
            poll_timeout_seconds=settings.max_poll_timeout_seconds,
        )

        async def send(user_id: int) -> None:
            miniapp_url = build_miniapp_url(
                user_id=user_id,
                tenant_slug=tenant_slug,
                view=view,
                product_id=product_id,
            )
            attachments = miniapp_keyboard(button_label, miniapp_url, payload=launch_payload)
            if image_url:
                attachments.insert(0, {"type": "image", "payload": {"url": image_url}})
            await asyncio.to_thread(
                client.send_message,
                text=text,
                attachments=attachments,
                user_id=user_id,
            )

        results = await asyncio.gather(
            *(send(user_id) for user_id in user_ids),
            return_exceptions=True,
        )
        for user_id, result in zip(user_ids, results, strict=True):
            if isinstance(result, Exception):
                logger.warning(
                    "Не удалось отправить уведомление пользователю %s: %s",
                    user_id,
                    result,
                )

    task = asyncio.create_task(deliver())
    _background_tasks.add(task)
    task.add_done_callback(_log_notification_task_error)


async def schedule_staff_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    event_key: str,
    title: str,
    message: str | None = None,
    facts: list[tuple[str, str]] | None = None,
    view: str = "dashboard",
    button_label: str = "Открыть Algo MAX",
    exclude_user_id: int | None = None,
    launch_payload: str | None = None,
) -> None:
    settings = get_settings()
    if not settings.max_order_notifications_enabled or is_placeholder(settings.max_bot_token):
        return

    try:
        user_ids = await staff_notification_user_ids(
            db,
            tenant_id=UUID(str(tenant.id)),
            event_key=event_key,
        )
    except Exception as exc:
        logger.warning(
            "Не удалось определить сотрудников для уведомления %s: %s",
            event_key,
            exc,
        )
        return

    if exclude_user_id is not None:
        user_ids.discard(exclude_user_id)
    _schedule_direct_notification(
        user_ids=user_ids,
        tenant_slug=tenant.slug,
        text=_notification_text(title, message=message, facts=facts or []),
        view=view,
        button_label=button_label,
        launch_payload=launch_payload,
    )


def new_order_staff_facts(
    *,
    buyer_role: StudentAccessRole,
    buyer_name: str | None,
    student_name: str,
    items: list[tuple[str, int]],
) -> list[tuple[str, str]]:
    student_name = " ".join(student_name.split())
    if buyer_role == StudentAccessRole.PARENT:
        parent = " ".join((buyer_name or "").split())
        recipient = f"ученик — {student_name}"
        buyer = ("Заказал (родитель)", f"{parent}, {recipient}" if parent else recipient)
    else:
        buyer = ("Заказал (ученик)", student_name)

    # Leave space for both names and quantities even with 20 long product names.
    name_limit = 3300 // len(items)
    products = []
    for name, quantity in items:
        name = " ".join(name.split())
        if len(name) > name_limit:
            name = name[:name_limit - 1] + "…"
        products.append(f"{name} × {quantity}" if quantity > 1 else name)
    label = "Товар" if len(items) == 1 and items[0][1] == 1 else "Товары"
    return [buyer, (label, ", ".join(products))]


async def schedule_staff_order_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    order: Order,
    student: Student,
    event_key: str,
    title: str,
    actor_name: str | None = None,
    message: str | None = None,
    extra_facts: list[tuple[str, str]] | None = None,
    exclude_user_id: int | None = None,
) -> None:
    facts = []
    if event_key != "orders.created":
        facts = [
            ("Заказ", f"№{order.public_number}"),
            ("Ученик", student.display_name),
            ("Сумма", f"{order.total_astrocoins} AC"),
        ]
        if actor_name:
            facts.append(("Изменил", actor_name))
    if extra_facts:
        facts.extend(extra_facts)
    if event_key not in {"orders.insufficient_stock", "orders.problem"}:
        if not order_notifications_enabled():
            return
        recipients = await staff_notification_user_ids(db, tenant_id=tenant.id, event_key=event_key)
        if exclude_user_id is not None:
            recipients.discard(exclude_user_id)
        await _enqueue_order_notification(
            db, order=order, user_ids=recipients, event_key=event_key,
            message=_notification_text(title, message=message, facts=facts),
            button_label="Открыть заказы",
        )
        return
    await schedule_staff_notification(
        db,
        tenant=tenant,
        event_key=event_key,
        title=title,
        message=message,
        facts=facts,
        view="orders",
        button_label="Открыть заказы",
        launch_payload=f"order_{order.id}",
        exclude_user_id=exclude_user_id,
    )


async def schedule_new_product_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    product: Product,
) -> None:
    settings = get_settings()
    if not settings.max_order_notifications_enabled or is_placeholder(settings.max_bot_token):
        return
    user_ids = await _tenant_customer_user_ids(db, tenant_id=UUID(str(tenant.id)))
    text = _notification_text(
        "Новый товар в магазине",
        message=product.name,
        facts=[("Цена", f"{product.price_astrocoins} AC")],
    )
    _schedule_direct_notification(
        user_ids=user_ids,
        tenant_slug=tenant.slug,
        text=text,
        view="store",
        button_label="Посмотреть товар",
        product_id=str(product.id),
        image_url=product.photo_url,
    )


async def schedule_product_import_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    products_count: int,
) -> None:
    settings = get_settings()
    if (
        products_count < 1
        or not settings.max_order_notifications_enabled
        or is_placeholder(settings.max_bot_token)
    ):
        return
    try:
        user_ids = await _tenant_customer_user_ids(db, tenant_id=UUID(str(tenant.id)))
    except Exception as exc:
        logger.warning("Не удалось определить получателей уведомления об импорте: %s", exc)
        return
    _schedule_direct_notification(
        user_ids=user_ids,
        tenant_slug=tenant.slug,
        text=_notification_text(
            "Каталог магазина обновлен",
            message="В магазине появились новые товары.",
            facts=[("Добавлено товаров", str(products_count))],
        ),
        view="store",
        button_label="Открыть магазин",
    )


async def schedule_low_stock_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    product: Product,
    inventory: WarehouseInventory,
) -> None:
    settings = get_settings()
    if not settings.max_order_notifications_enabled or is_placeholder(settings.max_bot_token):
        return
    user_ids = await staff_notification_user_ids(
        db,
        tenant_id=UUID(str(tenant.id)),
        event_key="inventory.low_stock",
    )
    warehouse_name = inventory.warehouse.name if inventory.warehouse else "Склад"
    free_quantity = max(inventory.available_quantity - inventory.reserved_quantity, 0)
    _schedule_direct_notification(
        user_ids=user_ids,
        tenant_slug=tenant.slug,
        text=_notification_text(
            "Заканчивается товар",
            message=product.name,
            facts=[
                ("Склад", warehouse_name),
                ("Доступно", f"{free_quantity} шт."),
            ],
        ),
        view="admin",
        button_label="Товары и остатки",
        product_id=str(product.id),
    )


async def schedule_low_digital_codes_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    product: Product,
    available_codes: int,
) -> None:
    await schedule_staff_notification(
        db,
        tenant=tenant,
        event_key="inventory.digital_codes_low",
        title="Заканчиваются коды для автовыдачи",
        message=product.name,
        facts=[
            ("Осталось кодов", str(max(available_codes, 0))),
        ],
        view="admin",
        button_label="Добавить коды",
    )


async def schedule_order_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    order: Order,
    student: Student,
    balance_after: int | None = None,
    issued_codes: list[str] | None = None,
    instruction_attachment: dict | None = None,
) -> None:
    if not order_notifications_enabled():
        return
    user_ids = await _recipient_user_ids(db, tenant=tenant, student=student)
    message = _order_message(
        order=order, student=student, balance_after=balance_after, issued_codes=issued_codes,
    )
    if instruction_attachment:
        message += "\n\nИнструкция доступна в карточке заказа."
    await _enqueue_order_notification(
        db, order=order, user_ids=user_ids, event_key="customer", message=message,
        button_label="Открыть заказ", attachment=instruction_attachment,
    )


async def schedule_order_edit_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    order: Order,
    student: Student,
    change_id: str,
    description: str,
    refund: int,
    notify_family: bool,
) -> None:
    if not notify_family or not order_notifications_enabled():
        return

    # The pending warehouse confirmation may still carry the old total.
    await db.execute(
        update(OrderNotification)
        .where(
            OrderNotification.order_id == order.id,
            OrderNotification.order_status == OrderStatus.AWAITING_DELIVERY.value,
            OrderNotification.event_key == "customer",
            OrderNotification.processed_at.is_(None),
        )
        .values(processed_at=datetime.now(UTC), last_error="order_edited")
    )
    cancelled = order.status == OrderStatus.CANCELLED
    title = f"Заказ №{order.public_number} " + ("отменён" if cancelled else "изменён")
    payment = "Баланс не изменился." if cancelled else "Доплата не нужна."
    if refund:
        payment = f"На баланс вернули {refund} AC."
    message = _notification_text(
        title,
        message=f"{description}\n{payment}",
        facts=[("Ученик", student.display_name)],
    )
    # One edit per recipient, even on retries. Full cancellation consumes the usual
    # cancellation key so that the ordinary status notice cannot duplicate it.
    event_key = "customer" if cancelled else f"{_CUSTOMER_EDIT}{change_id}"
    await _enqueue_order_notification(
        db, order=order, user_ids=await _recipient_user_ids(db, tenant=tenant, student=student),
        event_key=event_key, message=message, button_label="Открыть заказ",
    )


async def _enqueue_order_notification(
    db: AsyncSession, *, order: Order, user_ids: set[int], event_key: str,
    message: str, button_label: str, attachment: dict | None = None,
) -> None:
    if not user_ids:
        return
    scheduled = set(await db.scalars(select(OrderNotification.max_user_id).where(
        OrderNotification.order_id == order.id,
        OrderNotification.order_status == order.status.value,
        OrderNotification.event_key == event_key,
        OrderNotification.max_user_id.in_(user_ids),
    )))
    now = datetime.now(UTC)
    for user_id in user_ids - scheduled:
        db.add(OrderNotification(
            order_id=order.id,
            order_status=order.status.value,
            event_key=event_key,
            max_user_id=user_id,
            message=message,
            button_label=button_label,
            attachment=attachment,
            next_attempt_at=now,
        ))


def order_notifications_enabled() -> bool:
    settings = get_settings()
    return settings.max_order_notifications_enabled and not is_placeholder(settings.max_bot_token)


async def deliver_next_order_notification(
    db: AsyncSession, client: MaxApiClient, *, now: datetime | None = None,
) -> bool:
    now = now or datetime.now(UTC)
    notice = await db.scalar(
        select(OrderNotification)
        .where(
            OrderNotification.processed_at.is_(None),
            OrderNotification.next_attempt_at <= now,
        )
        .order_by(OrderNotification.next_attempt_at, OrderNotification.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    if notice is None:
        return False

    order = await db.get(Order, notice.order_id)
    tenant = await db.get(Tenant, order.tenant_id)
    student = await db.get(Student, order.student_id)
    is_edit = notice.event_key.startswith(_CUSTOMER_EDIT)
    if notice.event_key == "customer" or is_edit:
        recipients = await _recipient_user_ids(db, tenant=tenant, student=student)
    else:
        recipients = await staff_notification_user_ids(
            db, tenant_id=tenant.id, event_key=notice.event_key,
        )
    outcome = "sent"
    # An edit is a completed action (possibly a refund), not a status snapshot.
    if notice.max_user_id not in recipients or (
        not is_edit and order.status.value != notice.order_status
    ):
        outcome = "skipped"
        notice.processed_at = now
        notice.last_error = (
            "recipient_unavailable" if notice.max_user_id not in recipients
            else "order_status_changed"
        )
    else:
        url = build_miniapp_url(user_id=notice.max_user_id, tenant_slug=tenant.slug, view="orders")
        attachments = miniapp_keyboard(notice.button_label, url, payload=f"order_{order.id}")
        if notice.attachment:
            attachments.insert(0, notice.attachment)
        text = notice.message
        if is_edit and order.status.value == notice.order_status:
            text += f"\nСтатус: {_order_status_text(order.status)}"
        notice.attempts += 1
        try:
            await asyncio.to_thread(
                client.send_message, text=text, attachments=attachments, user_id=notice.max_user_id,
            )
        except Exception as error:
            notice.last_error = type(error).__name__
            if notice.attachment and notice.attempts >= 3:
                # The instruction stays in the order if MAX invalidates the upload.
                notice.attachment = None
            if notice.attempts < 8:
                delay = min(1800, 10 * 2 ** notice.attempts)
                notice.next_attempt_at = now + timedelta(seconds=delay)
                await db.commit()
                return True
            notice.processed_at = now
            outcome = "failed"
        else:
            notice.processed_at = notice.delivered_at = now
            notice.last_error = None
    notice.attachment = None
    db.add(AuditLog(
        tenant_id=tenant.id, action=f"order_notification.{outcome}", entity_type="order",
        entity_id=str(order.id), payload={
            "order_number": order.order_number,
            "public_number": order.public_number, "student_id": str(student.id),
            "status": notice.order_status, "attempts": notice.attempts,
            "notification_event": notice.event_key,
            "outcome": "error" if outcome == "failed" else "success",
            "recipient_max_id": notice.max_user_id, "last_error": notice.last_error,
        },
    ))
    await db.commit()
    return True


async def order_notification_loop() -> None:
    from app.db.session import AsyncSessionLocal

    settings = get_settings()
    client = MaxApiClient(
        settings.max_bot_token or "", settings.max_api_base,
        timeout_seconds=settings.max_api_timeout_seconds,
    )
    while True:
        handled = False
        try:
            async with AsyncSessionLocal() as db:
                handled = await deliver_next_order_notification(db, client)
        except Exception:
            logger.exception("Order notification worker failed")
        await asyncio.sleep(.2 if handled else 4)


def _log_notification_task_error(task: asyncio.Task[None]) -> None:
    _background_tasks.discard(task)
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        logger.warning("Ошибка фоновой отправки MAX-уведомления: %s", error)


async def _bank_recipient_user_ids(
    db: AsyncSession,
    *,
    tenant: Tenant,
    students: list[Student],
) -> set[int]:
    user_ids: set[int] = set()
    for student in students:
        user_ids.update(await _recipient_user_ids(db, tenant=tenant, student=student))
    return user_ids


def _rate_label(rate_bps: int) -> str:
    return f"{rate_bps // 100},{rate_bps % 100:02d}% годовых"


async def schedule_bank_top_up_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    student: Student,
    amount: int,
    personal_balance: int,
    bank_balance: int,
    maturity_on: date,
) -> None:
    settings = get_settings()
    if not settings.max_order_notifications_enabled or is_placeholder(settings.max_bot_token):
        return
    user_ids = await _bank_recipient_user_ids(db, tenant=tenant, students=[student])
    _schedule_direct_notification(
        user_ids=user_ids,
        tenant_slug=tenant.slug,
        text=_notification_text(
            "Вклад пополнен",
            message="Пополнение начнет приносить доход со следующего дня.",
            facts=[
                ("Ученик", student.display_name),
                ("Пополнение", f"{amount} AC"),
                ("Личный счет", f"{personal_balance} AC"),
                ("В банке", f"{bank_balance} AC"),
                ("Срок", maturity_on.strftime("%d.%m.%Y")),
            ],
        ),
        view="bank",
        button_label="Открыть банк",
    )


async def schedule_bank_rate_change_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    students: list[Student],
    old_rate_bps: int,
    new_rate_bps: int,
    effective_on: date,
) -> None:
    settings = get_settings()
    if (
        not students
        or not settings.max_order_notifications_enabled
        or is_placeholder(settings.max_bot_token)
    ):
        return
    user_ids = await _bank_recipient_user_ids(db, tenant=tenant, students=students)
    _schedule_direct_notification(
        user_ids=user_ids,
        tenant_slug=tenant.slug,
        text=_notification_text(
            "Изменилась ставка по вкладу",
            facts=[
                ("Было", _rate_label(old_rate_bps)),
                ("Стало", _rate_label(new_rate_bps)),
                ("Действует с", effective_on.strftime("%d.%m.%Y")),
            ],
        ),
        view="bank",
        button_label="Открыть банк",
    )


async def schedule_bank_early_close_notification(
    db: AsyncSession,
    *,
    tenant: Tenant,
    student: Student,
    returned_principal: int,
    forfeited_interest: int,
    personal_balance: int,
) -> None:
    settings = get_settings()
    if not settings.max_order_notifications_enabled or is_placeholder(settings.max_bot_token):
        return
    user_ids = await _bank_recipient_user_ids(db, tenant=tenant, students=[student])
    _schedule_direct_notification(
        user_ids=user_ids,
        tenant_slug=tenant.slug,
        text=_notification_text(
            "Вклад закрыт досрочно",
            message="Непричисленный доход не выплачен.",
            facts=[
                ("Ученик", student.display_name),
                ("Возвращено", f"{returned_principal} AC"),
                ("Аннулировано процентов", f"{forfeited_interest} AC"),
                ("Личный счет", f"{personal_balance} AC"),
            ],
        ),
        view="bank",
        button_label="Открыть банк",
    )
