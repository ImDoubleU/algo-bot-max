"""Request identities and replay checks for miniapp orders and accruals."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums import LedgerDirection
from app.models.store import Order, OrderItem
from app.models.student import AstrocoinLedgerEntry
from app.schemas.miniapp import MiniAppAccrualCreate, MiniAppOrderCreate
from app.services.product_recipient import recipient_matches


class MiniAppStoreError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def order_quantities_and_recipients(
    payload: MiniAppOrderCreate,
) -> tuple[dict[UUID, int], dict[UUID, str | None]]:
    quantities: dict[UUID, int] = {}
    for item in payload.items:
        quantities[item.product_id] = quantities.get(item.product_id, 0) + item.quantity
    if any(quantity > 20 for quantity in quantities.values()):
        raise MiniAppStoreError("В одном заказе можно указать не больше 20 штук одного товара")
    recipients: dict[UUID, str | None] = {}
    for item in payload.items:
        value = (item.recipient_value or "").strip() or None
        if item.product_id in recipients and recipients[item.product_id] != value:
            raise MiniAppStoreError("Один товар нельзя оформить на разные аккаунты в одном заказе")
        recipients[item.product_id] = value
    return quantities, recipients


async def existing_order_request(
    db: AsyncSession, *, tenant_id: UUID, account_id: UUID, request_key: str,
    student_id: UUID, comment: str | None, quantities: dict[UUID, int],
    recipients: dict[UUID, str | None],
) -> Order | None:
    order = await db.scalar(
        select(Order)
        .where(
            Order.tenant_id == tenant_id,
            Order.created_by_account_id == account_id,
            Order.client_request_id == request_key,
        )
        .options(
            selectinload(Order.items).selectinload(OrderItem.product),
            selectinload(Order.items).selectinload(OrderItem.digital_codes),
            selectinload(Order.items).selectinload(OrderItem.warehouse),
            selectinload(Order.items).selectinload(OrderItem.reserved_warehouse),
            selectinload(Order.status_history),
        )
    )
    if order is None:
        return None
    existing_quantities: dict[UUID, int] = {}
    for item in order.items:
        existing_quantities[item.product_id] = existing_quantities.get(item.product_id, 0) + item.quantity
    if (
        order.student_id != student_id
        or order.comment != comment
        or existing_quantities != quantities
        or any(
            not recipient_matches(item.recipient_field, item.recipient_value, recipients.get(item.product_id))
            for item in order.items
        )
    ):
        raise MiniAppStoreError("Этот ключ запроса уже использован для другого заказа", status_code=409)
    return order


def accrual_request_prefix(request_key: str) -> str:
    return f"miniapp_accrual:{request_key}:"


async def existing_accrual_request(
    db: AsyncSession, *, tenant_id: UUID, account_id: UUID, request_key: str,
    payload: MiniAppAccrualCreate, expected_keys: set[str],
) -> list[AstrocoinLedgerEntry]:
    entries = list(await db.scalars(select(AstrocoinLedgerEntry).where(
        AstrocoinLedgerEntry.idempotency_key.startswith(accrual_request_prefix(request_key), autoescape=True),
    )))
    if entries and (
        {entry.idempotency_key for entry in entries} != expected_keys
        or any(
            entry.tenant_id != tenant_id
            or entry.actor_account_id != account_id
            or entry.direction != LedgerDirection.CREDIT
            or entry.amount != payload.amount
            or entry.reason != payload.reason
            or entry.comment != payload.comment
            for entry in entries
        )
    ):
        raise MiniAppStoreError("Этот ключ запроса уже использован для другого начисления", status_code=409)
    return entries
