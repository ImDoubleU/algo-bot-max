"""Changes during order picking. The caller locks the order and commits."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.audit import AuditLog
from app.models.enums import (
    LedgerCategory,
    LedgerDirection,
    OrderStatus,
    ProductFulfillmentType,
    ProductStatus,
    StaffRole,
    StockMovementType,
)
from app.models.store import Order, OrderItem, OrderStatusHistory, Product, WarehouseInventory
from app.models.student import AstrocoinLedgerEntry, Wallet
from app.schemas.miniapp import MiniAppOrderItemEdit
from app.services.miniapp_requests import MiniAppStoreError
from app.services.warehouse import (
    available_for_reservation,
    build_stock_movement,
    release_reservation,
    reserve_inventory,
)
from app.services.warehouse_access import accessible_product_filter, accessible_warehouse_ids

EDIT_EVENT = "miniapp_order.item_edited"


@dataclass(frozen=True)
class ItemChange:
    change_id: str
    description: str
    refund: int
    balance_after: int | None
    replayed: bool = False


def _validate_item(order: Order, edit: MiniAppOrderItemEdit) -> OrderItem:
    # Both «Собрать» and «Распределить» share the status awaiting_delivery.
    if order.status != OrderStatus.AWAITING_DELIVERY or not any(
        not row.is_picked and row.product.fulfillment_type == ProductFulfillmentType.WAREHOUSE
        for row in order.items
    ):
        raise MiniAppStoreError("Изменить товар можно только на этапе сборки", status_code=409)
    item = next((row for row in order.items if row.id == edit.order_item_id), None)
    if not item:
        raise MiniAppStoreError("Позиция заказа не найдена", status_code=404)
    if not item.warehouse_id or item.product.fulfillment_type != ProductFulfillmentType.WAREHOUSE:
        raise MiniAppStoreError(
            "Изменить можно только товар с назначенным складом", status_code=409
        )
    if (
        order.status != edit.expected_status
        or order.total_astrocoins != edit.expected_order_total
        or len(order.items) != edit.expected_item_count
        or item.quantity != edit.expected_quantity
        or item.product_id != edit.expected_product_id
        or item.warehouse_id != edit.expected_warehouse_id
        or item.unit_price_astrocoins != edit.expected_unit_price
    ):
        raise MiniAppStoreError(
            "Заказ уже изменился. Обновите его и проверьте состав", status_code=409
        )
    if edit.reason == "other" and not (edit.comment or "").strip():
        raise MiniAppStoreError("Укажите причину изменения")
    if edit.quantity > item.quantity:
        raise MiniAppStoreError("Количество больше, чем в заказе")
    if edit.quantity != item.quantity and (edit.reason == "out_of_stock" or edit.action == "move"):
        raise MiniAppStoreError("В этом случае нужно изменить всю позицию")
    if edit.action == "replace":
        if not edit.product_id or edit.expected_new_price is None:
            raise MiniAppStoreError("Выберите товар для замены")
        if any(row.product_id == edit.product_id for row in order.items):
            raise MiniAppStoreError("Этот товар уже есть в заказе")
    elif edit.product_id is not None or edit.expected_new_price is not None:
        raise MiniAppStoreError("Новый товар указывается только при замене")
    if edit.action == "remove":
        if edit.warehouse_id is not None:
            raise MiniAppStoreError("Для удаления не нужен новый склад")
    elif not edit.warehouse_id:
        raise MiniAppStoreError("Выберите склад")
    elif edit.action == "move" and item.warehouse_id == edit.warehouse_id:
        raise MiniAppStoreError("Выберите другой склад")
    if (
        item.total_price_astrocoins != item.unit_price_astrocoins * item.quantity
        or sum(row.total_price_astrocoins for row in order.items) != order.total_astrocoins
    ):
        raise MiniAppStoreError("Сумма заказа не совпадает с составом", status_code=409)
    return item


async def _lock_inventory(
    db: AsyncSession,
    item: OrderItem,
    edit: MiniAppOrderItemEdit,
) -> tuple[WarehouseInventory, WarehouseInventory | None, Product | None]:
    source_key = (item.product_id, item.warehouse_id)
    keys = [source_key]
    product = None
    if edit.warehouse_id:
        product = await db.scalar(
            select(Product)
            .where(
                Product.id == (edit.product_id or item.product_id),
                accessible_product_filter(item.tenant_id),
                Product.status == ProductStatus.ACTIVE,
                Product.fulfillment_type == ProductFulfillmentType.WAREHOUSE,
            )
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
        if product is None:
            raise MiniAppStoreError("Товар недоступен для заказа", status_code=409)
        if edit.action == "replace" and product.price_astrocoins != edit.expected_new_price:
            raise MiniAppStoreError("Цена изменилась. Выберите товар заново", status_code=409)
        keys.append((product.id, edit.warehouse_id))
    visible = await accessible_warehouse_ids(db, tenant_id=item.tenant_id)
    if any(warehouse_id not in visible for _, warehouse_id in keys):
        raise MiniAppStoreError("Склад недоступен в этом городе", status_code=404)

    # Always lock both rows in the same order, including for opposite warehouse moves.
    rows = await db.scalars(
        select(WarehouseInventory)
        .where(tuple_(WarehouseInventory.product_id, WarehouseInventory.warehouse_id).in_(keys))
        .order_by(WarehouseInventory.product_id, WarehouseInventory.id)
        .with_for_update()
        .execution_options(populate_existing=True)
        .options(selectinload(WarehouseInventory.warehouse))
    )
    stocks = {(row.product_id, row.warehouse_id): row for row in rows}
    source = stocks.get(source_key)
    if not source or source.reserved_quantity < item.quantity:
        raise MiniAppStoreError("Не найден резерв исходного товара", status_code=409)
    if (
        edit.reason == "out_of_stock"
        and edit.expected_source_stock is not None
        and source.available_quantity != edit.expected_source_stock
    ):
        raise MiniAppStoreError(
            "Остаток на складе изменился. Обновите заказ перед обнулением", status_code=409
        )
    target = stocks.get(keys[1]) if product else None
    if product and (
        not target or not target.is_active or available_for_reservation(target) < edit.quantity
    ):
        raise MiniAppStoreError("На выбранном складе недостаточно товара", status_code=409)
    return source, target, product


async def _packed_elsewhere(db: AsyncSession, item: OrderItem) -> int:
    # Stock is only debited at issue. Boxes already packed from a shared warehouse
    # (including other cities) are not on the empty shelf and still need that debit.
    return await db.scalar(
        select(func.coalesce(func.sum(OrderItem.quantity), 0))
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            OrderItem.id != item.id,
            OrderItem.product_id == item.product_id,
            OrderItem.warehouse_id == item.warehouse_id,
            or_(
                (Order.status == OrderStatus.AWAITING_DELIVERY) & OrderItem.is_picked.is_(True),
                Order.status.in_(
                    {OrderStatus.DELIVERED_TO_VENUE, OrderStatus.TRANSFERRED_TO_TEACHER}
                ),
            ),
        )
    )


async def _change_reservations(
    db: AsyncSession,
    *,
    item: OrderItem,
    edit: MiniAppOrderItemEdit,
    actor_id: UUID,
    source: WarehouseInventory,
    target: WarehouseInventory | None,
    reason: str,
) -> None:
    movement = dict(actor_account_id=actor_id, order_id=item.order_id, comment=reason)
    write_off = 0
    if edit.reason == "out_of_stock":
        other_reservations = source.reserved_quantity - edit.quantity
        packed = await _packed_elsewhere(db, item) if other_reservations else 0
        write_off = max(0, source.available_quantity - min(packed, other_reservations))
    release_reservation(source, edit.quantity)
    db.add(
        build_stock_movement(
            inventory=source,
            movement_type=StockMovementType.RELEASE_RESERVE,
            quantity=edit.quantity,
            to_warehouse_id=source.warehouse_id,
            **movement,
        )
    )
    if write_off:
        db.add(
            build_stock_movement(
                inventory=source,
                movement_type=StockMovementType.ADJUSTMENT,
                quantity=write_off,
                from_warehouse_id=source.warehouse_id,
                **movement,
            )
        )
        source.available_quantity -= write_off
    if available_for_reservation(source) > 5:
        source.low_stock_notified = False
    if target:
        reserve_inventory(target, edit.quantity)
        db.add(
            build_stock_movement(
                inventory=target,
                movement_type=StockMovementType.RESERVE,
                quantity=edit.quantity,
                from_warehouse_id=target.warehouse_id,
                **movement,
            )
        )


async def _change_lines(
    db: AsyncSession,
    order: Order,
    item: OrderItem,
    edit: MiniAppOrderItemEdit,
    target: WarehouseInventory | None,
    product: Product | None,
    price: int,
    refund: int,
) -> None:
    partial = edit.quantity < item.quantity
    if not partial and not target and len(order.items) == 1:
        # Keep the original receipt for a cancelled order, as in normal cancellation.
        order.status = OrderStatus.CANCELLED
        order.cancellation_reason = "Последний товар убран из заказа"
        return
    order.total_astrocoins -= refund
    if partial:
        item.quantity -= edit.quantity
        item.total_price_astrocoins = item.quantity * item.unit_price_astrocoins
    else:
        order.items.remove(item)
        await db.delete(item)
    if target is None:
        return
    # A pending pick in another employee's session must not confirm the replacement.
    item = OrderItem(tenant_id=order.tenant_id, quantity=edit.quantity)
    order.items.append(item)
    item.product = product
    item.warehouse = target.warehouse
    item.reserved_warehouse = None
    item.unit_price_astrocoins = price
    item.total_price_astrocoins = price * item.quantity
    item.is_picked = False


async def apply_item_change(
    db: AsyncSession,
    *,
    order: Order,
    edit: MiniAppOrderItemEdit,
    actor_id: UUID,
    role: StaffRole,
) -> ItemChange:
    request = edit.model_dump(mode="json")
    previous = await db.scalar(
        select(AuditLog).where(
            AuditLog.tenant_id == order.tenant_id,
            AuditLog.actor_account_id == actor_id,
            AuditLog.entity_type == "order",
            AuditLog.entity_id == str(order.id),
            AuditLog.action == EDIT_EVENT,
            AuditLog.payload["request_key"].as_string() == edit.request_key,
        )
    )
    if previous:
        data = previous.payload
        if data["request"] != request:
            raise MiniAppStoreError(
                "Ключ запроса уже использован для другого изменения", status_code=409
            )
        return ItemChange(
            previous.id.hex,
            data["description"],
            data["refund_astrocoins"],
            data["balance_after"],
            replayed=True,
        )

    item = _validate_item(order, edit)
    before_status = order.status
    before_total = order.total_astrocoins
    old_name = item.product.name
    reason = "Товара нет" if edit.reason == "out_of_stock" else edit.comment.strip()
    # Lock the wallet before inventory, matching checkout's lock order.
    wallet = await db.scalar(
        select(Wallet)
        .where(Wallet.tenant_id == order.tenant_id, Wallet.student_id == order.student_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    source, target, product = await _lock_inventory(db, item, edit)
    old_stock = source.available_quantity
    unit_price = item.unit_price_astrocoins
    if edit.action == "replace":
        unit_price = min(unit_price, product.price_astrocoins)
        description = f"{old_name} → {product.name}, {edit.quantity} шт."
    elif edit.action == "move":
        description = (
            f"{old_name}, {edit.quantity} шт. · {source.warehouse.name} → {target.warehouse.name}"
        )
    else:
        unit_price = 0
        description = f"Убрали из заказа «{old_name}», {edit.quantity} шт."
    refund = (item.unit_price_astrocoins - unit_price) * edit.quantity
    if refund and not wallet:
        raise MiniAppStoreError("Кошелёк ученика не найден", status_code=409)

    change_id = uuid4()
    await _change_reservations(
        db, item=item, edit=edit, actor_id=actor_id, source=source, target=target, reason=reason
    )
    await _change_lines(db, order, item, edit, target, product, unit_price, refund)
    if refund:
        wallet.balance += refund
        db.add(
            AstrocoinLedgerEntry(
                tenant_id=order.tenant_id,
                wallet_id=wallet.id,
                student_id=order.student_id,
                actor_account_id=actor_id,
                idempotency_key=f"order:{order.id}:edit:{change_id.hex}",
                direction=LedgerDirection.REVERSAL,
                category=LedgerCategory.PURCHASE.value,
                amount=refund,
                reason=f"Возврат за изменение заказа №{order.public_number}",
                comment=description[:500],
            )
        )
    balance_after = wallet.balance if wallet else None
    summary = description + (f" Возврат {refund} АС." if refund else "")
    db.add(
        OrderStatusHistory(
            tenant_id=order.tenant_id,
            order_id=order.id,
            actor_account_id=actor_id,
            from_status=before_status,
            to_status=order.status,
            comment=summary[:500],
        )
    )
    db.add(
        AuditLog(
            id=change_id,
            tenant_id=order.tenant_id,
            actor_account_id=actor_id,
            action=EDIT_EVENT,
            entity_type="order",
            entity_id=str(order.id),
            payload={
                "order_number": order.order_number,
                "public_number": order.public_number,
                "student_id": str(order.student_id),
                "actor_role": role.value,
                "request_key": edit.request_key,
                "request": request,
                "description": description,
                "reason": reason,
                "detail": f"{summary} {reason}",
                "product_name": old_name,
                "new_product_name": product.name if product else None,
                "warehouse_name": source.warehouse.name,
                "new_warehouse_name": target.warehouse.name if target else None,
                "stock_before": old_stock,
                "stock_after": source.available_quantity,
                "new_unit_price": unit_price,
                "refund_astrocoins": refund,
                "balance_after": balance_after,
                "total_before": before_total,
                "total_after": before_total - refund,
                "status": order.status.value,
            },
        )
    )
    await db.flush()
    return ItemChange(change_id.hex, description, refund, balance_after)
