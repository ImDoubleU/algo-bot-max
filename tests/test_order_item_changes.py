from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.session import get_db_session
from app.main import create_app
from app.models.account import MaxAccount, StaffRoleAssignment, StaffVenueScope
from app.models.audit import AuditLog
from app.models.enums import LedgerDirection, OrderStatus, StaffRole, WarehouseType
from app.models.store import Product, Warehouse, WarehouseInventory
from app.models.student import AstrocoinLedgerEntry, Wallet
from app.models.tenant import Venue
from app.schemas import miniapp as schema
from app.services import miniapp as store
from app.services.warehouse import available_for_reservation
from tests.test_miniapp_store import db_session as _db_session
from tests.test_miniapp_store import grant_store_admin, seed_linked_student, seed_product

db_session = _db_session
TENANT = "nizhniy-novgorod-partner-a"
ACTOR = {"tenant_slug": TENANT, "max_user_id": 53364725}


@pytest.fixture(autouse=True)
def _disable_external_sheets(monkeypatch):
    monkeypatch.setattr(store, "_google_sheets_enabled", lambda: False)


async def _purchase(db, *, price=80, both=False, assign=True):
    """Two pens at 120 each, a second warehouse and a potential replacement."""
    student = await seed_linked_student(db)
    pen, old = await seed_product(db, student)
    second = Warehouse(
        tenant_id=student.tenant_id,
        slug="common",
        name="Общий",
        warehouse_type=WarehouseType.COMMON,
    )
    mug = Product(
        tenant_id=student.tenant_id,
        category_id=pen.category_id,
        sku="MUG",
        name="Кружка",
        price_astrocoins=price,
    )
    db.add_all([second, mug])
    await db.flush()
    spare = WarehouseInventory(
        tenant_id=student.tenant_id, warehouse_id=second.id, product_id=pen.id, available_quantity=7
    )
    new = WarehouseInventory(
        tenant_id=student.tenant_id, warehouse_id=second.id, product_id=mug.id, available_quantity=4
    )
    db.add_all([spare, new])
    await grant_store_admin(db, tenant_id=student.tenant_id)
    items = [schema.MiniAppOrderItemCreate(product_id=pen.id, quantity=2)]
    if both:
        items.append(schema.MiniAppOrderItemCreate(product_id=mug.id, quantity=1))
    result = await store.create_miniapp_order(
        db,
        payload=schema.MiniAppOrderCreate(**ACTOR, student_id=student.id, items=items),
        default_tenant_slug=TENANT,
    )
    if assign:
        result = await store.assign_miniapp_order_warehouses(
            db,
            order_id=result.order.id,
            payload=schema.MiniAppOrderWarehouseAssignmentCreate(
                **ACTOR,
                items=[
                    schema.MiniAppOrderWarehouseAssignmentItem(
                        product_id=stock.product_id, warehouse_id=stock.warehouse_id
                    )
                    for stock in ([old, new] if both else [old])
                ],
            ),
            default_tenant_slug=TENANT,
        )
    return result.order, old, new, spare


def _edit(order, target=None, *, action="replace", item=None, **values):
    item = item or order.items[0]
    return schema.MiniAppOrderItemEdit.model_validate(
        {
            **ACTOR,
            "order_item_id": item.id,
            "action": action,
            "quantity": item.quantity,
            "product_id": target.product_id if action == "replace" else None,
            "warehouse_id": target.warehouse_id if target else None,
            "reason": "other",
            "comment": "Ученик выбрал другой приз",
            "request_key": uuid4().hex,
            "expected_status": order.status,
            "expected_order_total": order.total_astrocoins,
            "expected_item_count": len(order.items),
            "expected_quantity": item.quantity,
            "expected_product_id": item.product_id,
            "expected_warehouse_id": item.warehouse_id or item.suggested_warehouse_id,
            "expected_unit_price": item.unit_price_astrocoins,
            "expected_new_price": 80 if action == "replace" else None,
            **values,
        }
    )


async def _apply(db, order, payload):
    result = await store.edit_miniapp_order_item(
        db, order_id=order.id, payload=payload, default_tenant_slug=TENANT
    )
    return result.order


async def _advance(db, order, operation):
    result = await operation(
        db,
        order_id=order.id,
        payload=schema.MiniAppOrderActionCreate(**ACTOR),
        default_tenant_slug=TENANT,
    )
    return result.order


async def _pick(db, order, *, item_id=None, picked=True):
    await store.set_miniapp_order_items_picked(
        db,
        payload=schema.MiniAppOrderItemPickBatchUpdate(
            **ACTOR,
            items=[
                schema.MiniAppOrderItemPickBatchItem(
                    order_id=order.id, order_item_id=item.id, is_picked=picked
                )
                for item in order.items
                if item_id is None or item.id == item_id
            ],
        ),
        default_tenant_slug=TENANT,
    )


async def _deliver(db, order):
    await _pick(db, order)
    return await _advance(db, order, store.mark_miniapp_order_delivered_to_venue)


async def _stock(db, stock):
    await db.refresh(stock)
    return stock.available_quantity, stock.reserved_quantity, stock.issued_quantity


async def _check_wallet(db, balance, *refunds):
    assert await db.scalar(select(Wallet.balance)) == balance
    entries = await db.scalars(
        select(AstrocoinLedgerEntry.amount).where(
            AstrocoinLedgerEntry.direction == LedgerDirection.REVERSAL
        )
    )
    assert sorted(entries) == sorted(refunds)


async def test_cheaper_replacement_refunds_once_then_issues_actual_goods(db_session):
    order, old, new, spare = await _purchase(db_session)
    payload = _edit(order, new, reason="out_of_stock", comment=None)
    changed = await _apply(db_session, order, payload)
    repeated = await _apply(db_session, order, payload)
    assert repeated.items == changed.items
    assert changed.public_number == order.public_number
    assert changed.items[0].id != order.items[0].id
    assert changed.total_astrocoins == 160
    (item,) = changed.items
    assert (item.product_name, item.quantity, item.unit_price_astrocoins) == ("Кружка", 2, 80)
    assert (item.product_id, item.warehouse_id) == (new.product_id, new.warehouse_id)
    assert await _stock(db_session, old) == (0, 0, 0)
    assert await _stock(db_session, spare) == (7, 0, 0)
    assert await _stock(db_session, new) == (4, 2, 0)
    await _check_wallet(db_session, 840, 80)
    edits = await db_session.scalars(
        select(AuditLog.payload).where(AuditLog.action == "miniapp_order.item_edited")
    )
    (event,) = edits
    assert (event["reason"], event["refund_astrocoins"]) == ("Товара нет", 80)
    assert (event["stock_before"], event["stock_after"]) == (5, 0)

    delivered = await _deliver(db_session, changed)
    teacher = await _advance(db_session, delivered, store.transfer_miniapp_order_to_teacher)
    issued = await _advance(db_session, teacher, store.issue_miniapp_order)
    assert issued.status == OrderStatus.ISSUED_TO_STUDENT
    assert await _stock(db_session, new) == (2, 0, 2)
    assert await _stock(db_session, old) == (0, 0, 0)
    with pytest.raises(store.MiniAppStoreError):
        await _apply(db_session, issued, _edit(issued, action="remove"))
    await _check_wallet(db_session, 840, 80)


@pytest.mark.parametrize("price", [120, 600])
async def test_no_extra_charge_even_when_catalog_total_exceeds_balance(db_session, price):
    order, old, new, _ = await _purchase(db_session, price=price)
    changed = await _apply(db_session, order, _edit(order, new, expected_new_price=price))
    assert changed.items[0].unit_price_astrocoins == 120
    assert changed.total_astrocoins == changed.items[0].total_price_astrocoins == 240
    assert await _stock(db_session, old) == (5, 0, 0)
    assert await _stock(db_session, new) == (4, 2, 0)
    await _check_wallet(db_session, 760)


async def test_old_picking_screen_cannot_confirm_replaced_item(db_session):
    order, _, new, _ = await _purchase(db_session)
    changed = await _apply(db_session, order, _edit(order, new))
    with pytest.raises(store.MiniAppStoreError, match="Позиция заказа не найдена"):
        await _pick(db_session, order)
    with pytest.raises(store.MiniAppStoreError, match="сборку"):
        await _advance(db_session, changed, store.mark_miniapp_order_delivered_to_venue)
    await _deliver(db_session, changed)


@pytest.mark.parametrize("picked", [False, True])
async def test_missing_stock_cannot_be_picked_or_reported_as_delivered(db_session, picked):
    order, old, _, spare = await _purchase(db_session)
    if picked:
        await _pick(db_session, order)
    old.available_quantity = 0
    await db_session.commit()
    with pytest.raises(store.MiniAppStoreError, match="не хватает товара"):
        if picked:
            await _advance(db_session, order, store.mark_miniapp_order_delivered_to_venue)
        else:
            await _pick(db_session, order)
    if picked:
        await _pick(db_session, order, picked=False)
    moved = await _apply(
        db_session, order, _edit(order, spare, action="move", reason="out_of_stock")
    )
    delivered = await _deliver(db_session, moved)
    assert delivered.status == OrderStatus.DELIVERED_TO_VENUE
    assert await _stock(db_session, old) == (0, 0, 0)
    assert await _stock(db_session, spare) == (7, 2, 0)


async def test_second_replacement_keeps_discount_and_final_refund_is_capped(db_session):
    order, old, new, _ = await _purchase(db_session)
    cheaper = await _apply(db_session, order, _edit(order, new))
    restored = await _apply(db_session, cheaper, _edit(cheaper, old, expected_new_price=120))
    assert restored.items[0].product_id == old.product_id
    assert restored.items[0].unit_price_astrocoins == 80
    assert restored.total_astrocoins == 160
    await _check_wallet(db_session, 840, 80)
    cancelled = await _apply(db_session, restored, _edit(restored, action="remove"))
    assert cancelled.status == OrderStatus.CANCELLED
    await _check_wallet(db_session, 1000, 80, 160)


async def test_partial_replacement_and_later_cancellation_refund_only_what_was_paid(db_session):
    order, old, new, _ = await _purchase(db_session)
    changed = await _apply(db_session, order, _edit(order, new, quantity=1))
    assert changed.total_astrocoins == 200
    assert {i.product_id: (i.quantity, i.total_price_astrocoins) for i in changed.items} == {
        old.product_id: (1, 120),
        new.product_id: (1, 80),
    }
    assert await _stock(db_session, old) == (5, 1, 0)
    assert await _stock(db_session, new) == (4, 1, 0)
    await _check_wallet(db_session, 800, 40)
    cancelled = await store.cancel_miniapp_order(
        db_session,
        order_id=order.id,
        payload=schema.MiniAppOrderCancelCreate(**ACTOR, reason="Передумали"),
        default_tenant_slug=TENANT,
    )
    assert cancelled.order.status == OrderStatus.CANCELLED
    assert await _stock(db_session, old) == (5, 0, 0)
    assert await _stock(db_session, new) == (4, 0, 0)
    await _check_wallet(db_session, 1000, 40, 200)


@pytest.mark.parametrize("action", ["replace", "move", "remove"])
async def test_edit_is_locked_from_completion_of_picking_onward(db_session, action):
    order, old, new, spare = await _purchase(db_session)
    target = {"replace": new, "move": spare, "remove": None}[action]
    stale = _edit(order, target, action=action, reason="out_of_stock")
    await _pick(db_session, order)
    # Even a form opened during picking cannot change a now fully picked order.
    with pytest.raises(store.MiniAppStoreError, match="только на этапе сборки"):
        await _apply(db_session, order, stale)
    for advance in (
        store.mark_miniapp_order_delivered_to_venue,
        store.transfer_miniapp_order_to_teacher,
    ):
        order = await _advance(db_session, order, advance)
        with pytest.raises(store.MiniAppStoreError, match="только на этапе сборки"):
            await _apply(db_session, order, _edit(order, target, action=action))
    assert await _stock(db_session, old) == (5, 2, 0)
    assert await _stock(db_session, new) == (4, 0, 0)
    assert await _stock(db_session, spare) == (7, 0, 0)
    await _check_wallet(db_session, 760)


async def test_removal_preserves_assembly_until_the_last_item_is_removed(db_session):
    order, old, _, _ = await _purchase(db_session)
    changed = await _apply(db_session, order, _edit(order, action="remove", quantity=1))
    assert changed.status == OrderStatus.AWAITING_DELIVERY
    assert changed.total_astrocoins == 120
    assert changed.items[0].quantity == 1
    assert await _stock(db_session, old) == (5, 1, 0)
    await _check_wallet(db_session, 880, 120)
    payload = _edit(changed, action="remove")
    for _ in range(2):
        cancelled = await _apply(db_session, changed, payload)
        assert cancelled.status == OrderStatus.CANCELLED
    assert await _stock(db_session, old) == (5, 0, 0)
    await _check_wallet(db_session, 1000, 120, 120)


async def test_move_out_of_stock_preserves_other_reservations(db_session):
    order, old, _, spare = await _purchase(db_session)
    await store.create_miniapp_order(
        db_session,
        payload=schema.MiniAppOrderCreate(
            **ACTOR,
            student_id=order.student_id,
            items=[schema.MiniAppOrderItemCreate(product_id=old.product_id, quantity=1)],
        ),
        default_tenant_slug=TENANT,
    )
    assert await _stock(db_session, old) == (5, 3, 0)
    payload = _edit(order, spare, action="move", reason="out_of_stock", comment=None)
    changed = await _apply(db_session, order, payload)
    assert changed.items[0].warehouse_id == spare.warehouse_id
    assert changed.items[0].product_id == old.product_id
    assert changed.total_astrocoins == 240
    assert await _stock(db_session, old) == (0, 1, 0)
    assert available_for_reservation(old) == 0
    assert await _stock(db_session, spare) == (7, 2, 0)
    await _check_wallet(db_session, 640)


@pytest.mark.parametrize("stage", ["packed", "delivered", "teacher"])
async def test_empty_shelf_preserves_other_packed_orders_but_not_new_picks(db_session, stage):
    order, old, new, _ = await _purchase(db_session)

    async def another_order():
        extra = await store.create_miniapp_order(
            db_session,
            payload=schema.MiniAppOrderCreate(
                **ACTOR,
                student_id=order.student_id,
                items=[schema.MiniAppOrderItemCreate(product_id=old.product_id, quantity=1)],
            ),
            default_tenant_slug=TENANT,
        )
        assigned = await store.assign_miniapp_order_warehouses(
            db_session,
            order_id=extra.order.id,
            payload=schema.MiniAppOrderWarehouseAssignmentCreate(
                **ACTOR,
                items=[
                    schema.MiniAppOrderWarehouseAssignmentItem(
                        product_id=old.product_id, warehouse_id=old.warehouse_id
                    )
                ],
            ),
            default_tenant_slug=TENANT,
        )
        return assigned.order

    packed = await another_order()
    waiting = await another_order()
    await _pick(db_session, packed)
    if stage != "packed":
        packed = await _advance(db_session, packed, store.mark_miniapp_order_delivered_to_venue)
    if stage == "teacher":
        packed = await _advance(db_session, packed, store.transfer_miniapp_order_to_teacher)
    await _apply(db_session, order, _edit(order, new, reason="out_of_stock", comment=None))
    assert await _stock(db_session, old) == (1, 2, 0)
    assert available_for_reservation(old) == 0
    with pytest.raises(store.MiniAppStoreError, match="не хватает товара"):
        await _pick(db_session, waiting)
    if stage == "packed":
        packed = await _advance(db_session, packed, store.mark_miniapp_order_delivered_to_venue)
    if stage != "teacher":
        packed = await _advance(db_session, packed, store.transfer_miniapp_order_to_teacher)
    await _advance(db_session, packed, store.issue_miniapp_order)
    assert await _stock(db_session, old) == (0, 1, 1)
    await _check_wallet(db_session, 600, 80)


async def test_cannot_replace_with_an_existing_product(db_session):
    order, old, new, _ = await _purchase(db_session, both=True)
    pen = next(item for item in order.items if item.product_id == old.product_id)
    with pytest.raises(store.MiniAppStoreError):
        await _apply(db_session, order, _edit(order, new, item=pen))
    assert await _stock(db_session, old) == (5, 2, 0)
    assert await _stock(db_session, new) == (4, 1, 0)
    await _check_wallet(db_session, 680)


async def test_remove_whole_line_keeps_other_goods_ready_for_issue(db_session):
    order, old, new, _ = await _purchase(db_session, both=True)
    mug = next(item for item in order.items if item.product_id == new.product_id)
    await _pick(db_session, order, item_id=mug.id)
    pen = next(item for item in order.items if item.product_id == old.product_id)
    payload = _edit(order, action="remove", item=pen, reason="out_of_stock", comment=None)
    changed = await _apply(db_session, order, payload)
    assert changed.status == OrderStatus.AWAITING_DELIVERY
    assert changed.total_astrocoins == 80
    (remaining,) = changed.items
    assert remaining.is_picked and remaining.product_id == new.product_id
    assert await _stock(db_session, old) == (0, 0, 0)
    with pytest.raises(store.MiniAppStoreError, match="только на этапе сборки"):
        await _apply(db_session, changed, _edit(changed, action="remove"))
    delivered = await _advance(db_session, changed, store.mark_miniapp_order_delivered_to_venue)
    teacher = await _advance(db_session, delivered, store.transfer_miniapp_order_to_teacher)
    await _advance(db_session, teacher, store.issue_miniapp_order)
    assert await _stock(db_session, new) == (3, 0, 1)
    await _check_wallet(db_session, 920, 240)


async def test_cannot_edit_provisional_reservation(db_session):
    order, old, new, _ = await _purchase(db_session, assign=False)
    with pytest.raises(store.MiniAppStoreError):
        await _apply(db_session, order, _edit(order, new))
    assert await _stock(db_session, old) == (5, 2, 0)
    assert await _stock(db_session, new) == (4, 0, 0)
    await _check_wallet(db_session, 760)


@pytest.mark.parametrize(
    "values",
    [
        {"expected_product_id": uuid4()},
        {"expected_order_total": 300},
        {"expected_item_count": 2},
        {"reason": "out_of_stock", "expected_source_stock": 4},
        {"expected_warehouse_id": uuid4()},
        {"expected_unit_price": 119},
        {"expected_new_price": 90},
        {"expected_quantity": 3},
        {"expected_status": OrderStatus.DELIVERED_TO_VENUE},
        {"comment": "   "},
        {"quantity": 3},
        {"reason": "out_of_stock", "quantity": 1},
        {"action": "move", "quantity": 1},
    ],
)
async def test_rejects_stale_or_invalid_edit_before_changing_stock_or_money(db_session, values):
    order, old, new, spare = await _purchase(db_session)
    target = spare if values.get("action") == "move" else new
    with pytest.raises(store.MiniAppStoreError):
        await _apply(db_session, order, _edit(order, target, **values))
    assert await _stock(db_session, old) == (5, 2, 0)
    assert await _stock(db_session, new) == (4, 0, 0)
    assert await _stock(db_session, spare) == (7, 0, 0)
    await _check_wallet(db_session, 760)


async def test_shortage_of_replacement_does_not_zero_original_stock(db_session):
    order, old, new, _ = await _purchase(db_session)
    new.reserved_quantity = 3
    await db_session.commit()
    with pytest.raises(store.MiniAppStoreError):
        await _apply(db_session, order, _edit(order, new, reason="out_of_stock"))
    assert await _stock(db_session, old) == (5, 2, 0)
    assert await _stock(db_session, new) == (4, 3, 0)
    await _check_wallet(db_session, 760)


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        (StaffRole.PARTNER_DIRECTOR, True),
        (StaffRole.SUPERADMIN, True),
        (StaffRole.TEACHER, False),
        (StaffRole.CURATOR, False),
        (None, False),
    ],
)
async def test_edit_access_including_own_teacher_and_parent(db_session, role, allowed):
    order, old, new, _ = await _purchase(db_session)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    account.display_name = order.teacher_name
    assignment = await db_session.scalar(select(StaffRoleAssignment))
    if role:
        assignment.role = role
    else:
        await db_session.delete(assignment)
    await db_session.commit()
    if allowed:
        changed = await _apply(db_session, order, _edit(order, new))
        assert changed.items[0].product_id == new.product_id
    else:
        with pytest.raises(store.MiniAppStoreError) as error:
            await _apply(db_session, order, _edit(order, new))
        assert error.value.status_code == 403
        assert await _stock(db_session, old) == (5, 2, 0)
        await _check_wallet(db_session, 760)


async def test_director_with_another_venue_scope_cannot_edit(db_session):
    order, old, new, _ = await _purchase(db_session)
    assignment = await db_session.scalar(select(StaffRoleAssignment))
    assignment.role = StaffRole.PARTNER_DIRECTOR
    venue = Venue(tenant_id=old.tenant_id, slug="other", name="Другая площадка")
    db_session.add(StaffVenueScope(assignment=assignment, venue=venue))
    await db_session.commit()
    with pytest.raises(store.MiniAppStoreError) as error:
        await _apply(db_session, order, _edit(order, new))
    assert error.value.status_code == 403
    assert await _stock(db_session, old) == (5, 2, 0)
    await _check_wallet(db_session, 760)


async def test_http_edit_validates_payload_and_detects_reused_key(db_session):
    order, _, new, _ = await _purchase(db_session)
    payload = _edit(order, new).model_dump(mode="json")
    endpoint = f"/api/v1/miniapp/orders/{order.id}/edit-item"
    app = create_app()

    async def override_session():
        yield db_session

    app.dependency_overrides[get_db_session] = override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        invalid = await client.post(endpoint, json={**payload, "quantity": 0})
        assert invalid.status_code == 422
        result = await client.post(endpoint, json=payload)
        assert result.status_code == 200, result.text
        assert result.json()["order"]["items"][0]["product_id"] == str(new.product_id)
        conflict = await client.post(endpoint, json={**payload, "comment": "Другая причина"})
        assert conflict.status_code == 409
    await _check_wallet(db_session, 840, 80)
