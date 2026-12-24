from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.base  # noqa: F401
import app.services.miniapp as miniapp_service
from app.models.account import (
    MaxAccount,
    StaffRoleAssignment,
    StaffVenueScope,
    StaffWarehousePreference,
)
from app.models.audit import AuditLog
from app.models.base import Base
from app.models.enums import (
    AssignmentStatus,
    LedgerCategory,
    LedgerDirection,
    OrderStatus,
    ProductCodeStatus,
    ProductFulfillmentType,
    ProductStatus,
    StaffRole,
    StockMovementType,
    StudentAccessRole,
    StudentAccessSource,
    StudentAccessStatus,
    WarehouseType,
)
from app.models.store import (
    Order,
    OrderItem,
    Product,
    ProductCategory,
    ProductCode,
    StockMovement,
    StudentCartItem,
    Warehouse,
    WarehouseInventory,
    WarehouseTenantLink,
)
from app.models.student import AstrocoinLedgerEntry, Student, StudentAccessLink, Wallet
from app.models.teaching import Course
from app.models.tenant import City, Tenant, Venue
from app.schemas.access import AccessLinkCreate
from app.schemas.miniapp import (
    MiniAppAccrualCreate,
    MiniAppBankDepositOpen,
    MiniAppDigitalOrderIssue,
    MiniAppDigitalOrderItemIssue,
    MiniAppInventoryAdjustmentCreate,
    MiniAppInventoryTransferCreate,
    MiniAppOrderActionCreate,
    MiniAppOrderCancelCreate,
    MiniAppOrderCreate,
    MiniAppOrderItemCreate,
    MiniAppOrderItemPickBatchItem,
    MiniAppOrderItemPickBatchUpdate,
    MiniAppOrderWarehouseAssignmentCreate,
    MiniAppOrderWarehouseAssignmentItem,
    MiniAppProductInventoryWrite,
    MiniAppProductUpsert,
    MiniAppStudentUpdate,
    MiniAppWarehousePreferenceUpdate,
    MiniAppWarehouseUpsert,
)
from app.services.access import create_contact_access_links
from app.services.bank import bank_local_date, open_bank_deposit
from app.services.crm_import import CrmStudentRow
from app.services.crm_sync import CrmSyncDefaults, upsert_crm_student_rows
from app.services.miniapp import (
    MiniAppStoreError,
    accrue_miniapp_astrocoins,
    adjust_miniapp_inventory,
    assign_miniapp_order_warehouses,
    cancel_miniapp_order,
    create_miniapp_order,
    delete_miniapp_product,
    delete_miniapp_warehouse,
    get_miniapp_ops_summary,
    issue_miniapp_order,
    list_miniapp_admin_history,
    list_miniapp_catalog,
    list_miniapp_student_registry,
    mark_miniapp_order_delivered_to_venue,
    set_miniapp_order_items_picked,
    set_miniapp_warehouse_preference,
    transfer_miniapp_inventory,
    update_miniapp_student,
    upsert_miniapp_product,
    upsert_miniapp_warehouse,
)


@pytest.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    await engine.dispose()


def crm_row() -> CrmStudentRow:
    return CrmStudentRow(
        row_number=2,
        deal_id="1357",
        uuid="uuid-1",
        lms_student_id="ST-001",
        first_name="Алиса",
        last_name="Васильева",
        group_name="Python Start, вс 10:00",
        course_name="Python Start",
        venue_name="Союзный 45",
        teacher_name="Олейник Д",
        city="Нижний Новгород",
        status_name="Активен",
        contact_ids="681",
        contact_names="Мама Алисы",
    )


async def seed_linked_student(db_session) -> Student:
    await upsert_crm_student_rows(
        db_session,
        [crm_row()],
        defaults=CrmSyncDefaults(partner_slug="partner-a", partner_name="Партнер A"),
    )
    links = await create_contact_access_links(
        db_session,
        AccessLinkCreate(
            tenant_slug="nizhniy-novgorod-partner-a",
            contact_id="681",
            max_user_id=53364725,
            role=StudentAccessRole.PARENT,
            username="parent_user",
            display_name="Родитель",
        ),
    )
    student = await db_session.scalar(select(Student).where(Student.id == links[0].student_id))
    assert student is not None

    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    assert wallet is not None
    wallet.balance = 1000
    await db_session.commit()
    return student


async def seed_product(db_session, student: Student) -> tuple[Product, WarehouseInventory]:
    category = ProductCategory(
        tenant_id=student.tenant_id,
        slug="gifts",
        name="Подарки",
        sort_order=10,
    )
    product = Product(
        tenant_id=student.tenant_id,
        category=category,
        sku="PEN-LOGO",
        name="Ручка металл с лого",
        description="Сувенир для учеников",
        price_astrocoins=120,
    )
    warehouse = Warehouse(
        tenant_id=student.tenant_id,
        venue_id=student.venue_id,
        slug="soyuznyy-45",
        name="Союзный 45",
        warehouse_type=WarehouseType.VENUE,
    )
    db_session.add_all([category, product, warehouse])
    await db_session.flush()

    inventory = WarehouseInventory(
        tenant_id=student.tenant_id,
        warehouse_id=warehouse.id,
        product_id=product.id,
        available_quantity=5,
    )
    db_session.add(inventory)
    await db_session.commit()
    return product, inventory


async def test_admin_can_update_complete_student_profile(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)

    registry = await update_miniapp_student(
        db_session,
        student_id=student.id,
        payload=MiniAppStudentUpdate(
            max_user_id=account.max_user_id,
            tenant_slug="nizhniy-novgorod-partner-a",
            first_name="Алина",
            last_name="Смирнова",
            birth_date=date(2013, 4, 15),
            lms_student_id=" ST-UPDATED ",
            crm_deal_id="deal-updated",
            crm_uuid="uuid-updated",
            group_name="Python Pro",
            course_name="Python",
            venue_name="Союзный 45",
            teacher_name="Олейник Дмитрий",
            status="departed",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    updated = registry.students[0]
    assert updated.display_name == "Смирнова Алина"
    assert updated.first_name == "Алина"
    assert updated.last_name == "Смирнова"
    assert updated.birth_date == date(2013, 4, 15)
    assert updated.lms_student_id == "ST-UPDATED"
    assert updated.crm_deal_id == "deal-updated"
    assert updated.crm_uuid == "uuid-updated"
    assert updated.group_name == "Python Pro"
    assert updated.course_name == "Python"
    assert updated.venue_name == "Союзный 45"
    assert updated.teacher_name == "Олейник Дмитрий"
    assert updated.status.value == "departed"
    assert set(updated.history[-1].changed_fields) >= {
        "first_name",
        "last_name",
        "lms_student_id",
        "status",
    }


async def test_profile_lists_unused_options_and_preserves_hidden_crm_keys(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)
    tenant = await db_session.get(Tenant, student.tenant_id)
    other, _ = await seed_second_city_student(db_session, source_tenant=tenant, account=account)
    studio = Venue(tenant_id=tenant.id, name="Студия", slug="old-name")
    db_session.add_all([
        studio,
        Course(tenant_id=tenant.id, name="Новый курс"),
        Course(tenant_id=tenant.id, name="Архив", is_active=False),
        Course(tenant_id=other.id, name="Чужой курс"),
        Venue(tenant_id=other.id, name="Чужой зал", slug="other"),
    ])
    await db_session.commit()
    registry = await list_miniapp_student_registry(
        db_session, max_user_id=account.max_user_id, tenant_slug=tenant.slug
    )
    assert {"Unity", "Новый курс", "Python Start"} <= set(registry.course_names)
    assert not {"Архив", "Чужой курс"}.intersection(registry.course_names)
    assert set(registry.venue_names) == {"Студия", "Союзный 45"}
    assert not registry.venue_scope_restricted
    updated = await update_miniapp_student(
        db_session,
        student_id=student.id,
        payload=MiniAppStudentUpdate(
            max_user_id=account.max_user_id,
            first_name=student.first_name,
            last_name=student.last_name,
            lms_student_id=student.lms_student_id,
            course_name="Новый курс",
            venue_name=studio.name,
            status=student.status,
        ),
        default_tenant_slug=tenant.slug,
    )
    row = updated.students[0]
    assert (row.crm_deal_id, row.crm_uuid) == ("1357", "uuid-1")
    assert row.parent_contact_ids == ["681"]
    assert (row.course_name, row.venue_name) == ("Новый курс", "Студия")
    assert student.venue_id == studio.id
    assert not {"crm_deal_id", "crm_uuid"}.intersection(row.history[-1].changed_fields)


async def test_admin_student_profile_rejects_duplicate_lms_id(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)
    admin_max_user_id = account.max_user_id
    second = Student(
        tenant_id=student.tenant_id,
        student_access_code="SECOND-STUDENT",
        lms_student_id="ST-002",
        first_name="Второй",
        last_name="Ученик",
    )
    db_session.add(second)
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="таким ID ученика уже есть"):
        await update_miniapp_student(
            db_session,
            student_id=second.id,
            payload=MiniAppStudentUpdate(
                max_user_id=admin_max_user_id,
                tenant_slug="nizhniy-novgorod-partner-a",
                first_name="Второй",
                last_name="Ученик",
                lms_student_id="ST-001",
                status="active",
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )

    await db_session.rollback()
    registry = await list_miniapp_student_registry(
        db_session,
        max_user_id=admin_max_user_id,
        tenant_slug="nizhniy-novgorod-partner-a",
    )
    assert len(registry.students) == 2


async def grant_store_admin(db_session, *, tenant_id: UUID) -> MaxAccount:
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()
    return account


async def seed_second_city_student(
    db_session,
    *,
    source_tenant: Tenant,
    account: MaxAccount,
) -> tuple[Tenant, Student]:
    city = City(slug="bor", name="Бор")
    db_session.add(city)
    await db_session.flush()
    tenant = Tenant(
        city_id=city.id,
        partner_id=source_tenant.partner_id,
        slug="bor-partner-a",
        name="Бор / Партнер A",
    )
    db_session.add(tenant)
    await db_session.flush()
    student = Student(
        tenant_id=tenant.id,
        student_access_code="BOR-STUDENT-001",
        first_name="Борис",
        last_name="Иванов",
    )
    db_session.add(student)
    await db_session.flush()
    db_session.add_all(
        [
            Wallet(tenant_id=tenant.id, student_id=student.id, balance=1000),
            StudentAccessLink(
                tenant_id=tenant.id,
                account_id=account.id,
                student_id=student.id,
                role=StudentAccessRole.PARENT,
                status=StudentAccessStatus.ACTIVE,
                source=StudentAccessSource.ADMIN,
            ),
            StaffRoleAssignment(
                tenant_id=tenant.id,
                account_id=account.id,
                role=StaffRole.ADMIN,
                status=AssignmentStatus.ACTIVE,
            ),
        ]
    )
    await db_session.commit()
    return tenant, student


async def test_shared_warehouse_exposes_one_stock_to_two_partner_cities(db_session) -> None:
    source_student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, source_student)
    account = await grant_store_admin(db_session, tenant_id=source_student.tenant_id)
    source_tenant = await db_session.get(Tenant, source_student.tenant_id)
    assert source_tenant is not None
    target_tenant, target_student = await seed_second_city_student(
        db_session,
        source_tenant=source_tenant,
        account=account,
    )

    linked_warehouse = await upsert_miniapp_warehouse(
        db_session,
        payload=MiniAppWarehouseUpsert(
            max_user_id=account.max_user_id,
            tenant_slug=target_tenant.slug,
            name="СОЮЗНЫЙ\u00a0  45",
        ),
        default_tenant_slug=source_tenant.slug,
    )

    assert linked_warehouse.id == inventory.warehouse_id
    assert linked_warehouse.is_owner is False
    link = await db_session.scalar(
        select(WarehouseTenantLink).where(
            WarehouseTenantLink.tenant_id == target_tenant.id,
            WarehouseTenantLink.warehouse_id == inventory.warehouse_id,
        )
    )
    assert link is not None

    target_catalog = await list_miniapp_catalog(
        db_session,
        tenant_slug=target_tenant.slug,
        max_user_id=account.max_user_id,
        include_inactive=True,
    )
    assert [warehouse.id for warehouse in target_catalog.warehouses] == [inventory.warehouse_id]
    assert [item.id for item in target_catalog.products] == [product.id]
    assert target_catalog.products[0].available_quantity == 5
    assert target_catalog.products[0].can_manage is True

    updated_product = await upsert_miniapp_product(
        db_session,
        payload=MiniAppProductUpsert(
            max_user_id=account.max_user_id,
            tenant_slug=target_tenant.slug,
            product_id=product.id,
            name="Общая ручка с логотипом",
            category_name="Подарки",
            price_astrocoins=150,
            inventories=[
                MiniAppProductInventoryWrite(
                    warehouse_id=inventory.warehouse_id,
                    stock_quantity=5,
                )
            ],
        ),
        default_tenant_slug=source_tenant.slug,
    )
    adjusted_inventory = await adjust_miniapp_inventory(
        db_session,
        payload=MiniAppInventoryAdjustmentCreate(
            max_user_id=account.max_user_id,
            tenant_slug=target_tenant.slug,
            product_id=product.id,
            warehouse_id=inventory.warehouse_id,
            available_quantity=7,
            comment="Инвентаризация общего склада из Бора",
        ),
        default_tenant_slug=source_tenant.slug,
    )
    await db_session.refresh(product)
    await db_session.refresh(inventory)
    category = await db_session.get(ProductCategory, product.category_id)
    assert updated_product.name == "Общая ручка с логотипом"
    assert product.tenant_id == source_tenant.id
    assert category is not None
    assert category.tenant_id == source_tenant.id
    assert adjusted_inventory.stock_quantity == 7
    assert inventory.available_quantity == 7

    created_order = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=account.max_user_id,
            tenant_slug=target_tenant.slug,
            student_id=target_student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=2)],
        ),
        default_tenant_slug=source_tenant.slug,
    )
    await db_session.refresh(inventory)
    assert inventory.reserved_quantity == 2

    await delete_miniapp_warehouse(
        db_session,
        warehouse_id=UUID(str(inventory.warehouse_id)),
        max_user_id=account.max_user_id,
        tenant_slug=target_tenant.slug,
        default_tenant_slug=source_tenant.slug,
    )
    assert await db_session.get(Warehouse, inventory.warehouse_id) is not None
    assert (
        await db_session.scalar(
            select(WarehouseTenantLink.id).where(
                WarehouseTenantLink.tenant_id == target_tenant.id,
                WarehouseTenantLink.warehouse_id == inventory.warehouse_id,
            )
        )
        is None
    )

    target_catalog = await list_miniapp_catalog(
        db_session,
        tenant_slug=target_tenant.slug,
        max_user_id=account.max_user_id,
    )
    assert target_catalog.warehouses == []
    assert target_catalog.products == []

    await cancel_miniapp_order(
        db_session,
        order_id=created_order.order.id,
        payload=MiniAppOrderCancelCreate(
            max_user_id=account.max_user_id,
            tenant_slug=target_tenant.slug,
            reason="Отмена после отключения склада",
        ),
        default_tenant_slug=source_tenant.slug,
    )
    await db_session.refresh(inventory)
    assert inventory.reserved_quantity == 0

    source_catalog = await list_miniapp_catalog(
        db_session,
        tenant_slug=source_tenant.slug,
        max_user_id=account.max_user_id,
    )
    assert [warehouse.id for warehouse in source_catalog.warehouses] == [inventory.warehouse_id]
    assert source_catalog.products[0].available_quantity == 7


async def test_order_waits_for_admin_warehouse_and_debits_wallet(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    secondary_warehouse = Warehouse(
        tenant_id=student.tenant_id,
        slug="secondary-stock",
        name="Дополнительный склад",
        warehouse_type=WarehouseType.COMMON,
    )
    db_session.add(secondary_warehouse)
    await db_session.flush()
    db_session.add(
        WarehouseInventory(
            tenant_id=student.tenant_id,
            warehouse_id=secondary_warehouse.id,
            product_id=product.id,
            available_quantity=4,
        )
    )
    db_session.add(
        StudentCartItem(
            tenant_id=student.tenant_id,
            student_id=student.id,
            product_id=product.id,
            quantity=2,
        )
    )
    await db_session.commit()

    catalog = await list_miniapp_catalog(
        db_session,
        tenant_slug="nizhniy-novgorod-partner-a",
        max_user_id=53364725,
    )

    assert len(catalog.products) == 1
    assert catalog.products[0].created_at == product.created_at
    # One item cannot be assembled from several warehouses, so 5 + 4 must not
    # be exposed as 9 purchasable units.
    assert catalog.products[0].available_quantity == 5

    created = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_id=student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=2)],
            comment="MAX mini app",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert created.order.status == OrderStatus.RESERVED
    assert created.order.total_astrocoins == 240
    assert len(created.order.status_history) == 1
    assert created.order.status_history[0].to_status == OrderStatus.RESERVED
    assert created.balance_after == 760
    assert created.items[0].warehouse_name is None
    assert created.items[0].warehouse_id is None
    assert created.items[0].suggested_warehouse_id == inventory.warehouse_id

    await db_session.refresh(inventory)
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    assert wallet is not None
    assert inventory.reserved_quantity == 2
    assert wallet.balance == 760
    assert await db_session.scalar(
        select(StudentCartItem.id).where(StudentCartItem.student_id == student.id)
    ) is None

    order_items = (await db_session.scalars(select(OrderItem))).all()
    ledger_entries = (await db_session.scalars(select(AstrocoinLedgerEntry))).all()
    assert len(order_items) == 1
    assert len(ledger_entries) == 1
    assert ledger_entries[0].direction == LedgerDirection.DEBIT
    assert ledger_entries[0].category == LedgerCategory.PURCHASE.value


async def test_student_order_requires_active_parent_link(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    parent_links = list(
        (
            await db_session.scalars(
                select(StudentAccessLink).where(
                    StudentAccessLink.tenant_id == student.tenant_id,
                    StudentAccessLink.student_id == student.id,
                    StudentAccessLink.role == StudentAccessRole.PARENT,
                )
            )
        ).all()
    )
    for parent_link in parent_links:
        parent_link.status = StudentAccessStatus.REVOKED

    child = MaxAccount(max_user_id=9904, display_name="Ученик")
    db_session.add(child)
    await db_session.flush()
    db_session.add(
        StudentAccessLink(
            tenant_id=student.tenant_id,
            account_id=child.id,
            student_id=student.id,
            role=StudentAccessRole.STUDENT,
            status=StudentAccessStatus.ACTIVE,
            source=StudentAccessSource.TEACHER_QR,
        )
    )
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="Сначала должен подключиться родитель"):
        await create_miniapp_order(
            db_session,
            payload=MiniAppOrderCreate(
                max_user_id=child.max_user_id,
                tenant_slug="nizhniy-novgorod-partner-a",
                student_id=student.id,
                items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )

    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    orders = list((await db_session.scalars(select(Order))).all())
    await db_session.refresh(inventory)
    assert wallet is not None
    assert wallet.balance == 1000
    assert orders == []
    assert inventory.reserved_quantity == 0


async def test_order_uses_personal_wallet_balance_not_total_with_bank(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, _inventory = await seed_product(db_session, student)
    tenant = await db_session.get(Tenant, student.tenant_id)
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    access_link = await db_session.scalar(
        select(StudentAccessLink).where(
            StudentAccessLink.student_id == student.id,
            StudentAccessLink.account.has(MaxAccount.max_user_id == 53364725),
        )
    )
    assert tenant is not None
    assert wallet is not None
    assert access_link is not None
    access_link.role = StudentAccessRole.STUDENT
    parent_account = MaxAccount(max_user_id=9905, display_name="Родитель")
    db_session.add(parent_account)
    await db_session.flush()
    parent_link = StudentAccessLink(
        tenant_id=student.tenant_id,
        account_id=parent_account.id,
        student_id=student.id,
        role=StudentAccessRole.PARENT,
        status=StudentAccessStatus.ACTIVE,
        source=StudentAccessSource.ADMIN,
    )
    db_session.add(parent_link)
    await db_session.flush()
    access_link.sponsor_access_link_id = parent_link.id
    wallet.balance = 200
    await db_session.commit()

    bank_summary = await open_bank_deposit(
        db_session,
        tenant_slug=tenant.slug,
        payload=MiniAppBankDepositOpen(
            max_user_id=53364725,
            tenant_slug=tenant.slug,
            student_id=student.id,
            amount=150,
            maturity_on=bank_local_date() + timedelta(days=30),
            request_key="store-personal-balance-bank-open",
        ),
    )
    assert bank_summary.personal_balance == 50
    assert bank_summary.bank_balance == 150
    assert bank_summary.total_balance == 200

    with pytest.raises(MiniAppStoreError, match="Недостаточно астрокоинов"):
        await create_miniapp_order(
            db_session,
            payload=MiniAppOrderCreate(
                max_user_id=53364725,
                tenant_slug=tenant.slug,
                student_id=student.id,
                items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
                request_key="store-personal-balance-order",
            ),
            default_tenant_slug=tenant.slug,
        )
    assert wallet.balance == 50


async def test_digital_product_issues_one_retained_code_and_is_idempotent(
    db_session,
    monkeypatch,
) -> None:
    low_code_notifications: list[int] = []

    async def capture_low_codes(*_args, available_codes: int, **_kwargs) -> None:
        low_code_notifications.append(available_codes)

    monkeypatch.setattr(
        miniapp_service,
        "schedule_low_digital_codes_notification",
        capture_low_codes,
    )
    student = await seed_linked_student(db_session)
    category = ProductCategory(
        tenant_id=student.tenant_id,
        slug="digital-gifts",
        name="Цифровые подарки",
        sort_order=10,
    )
    product = Product(
        tenant_id=student.tenant_id,
        category=category,
        sku="ROBLOX-100",
        name="Карта Roblox",
        price_astrocoins=200,
        fulfillment_type=ProductFulfillmentType.DIGITAL_CODE,
    )
    db_session.add_all([category, product])
    await db_session.flush()
    db_session.add_all(
        [
            ProductCode(tenant_id=student.tenant_id, product_id=product.id, code="RBX-ONE"),
            ProductCode(tenant_id=student.tenant_id, product_id=product.id, code="RBX-TWO"),
        ]
    )
    await db_session.commit()

    payload = MiniAppOrderCreate(
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        student_id=student.id,
        items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
        request_key="digital-order-001",
    )
    created = await create_miniapp_order(
        db_session,
        payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    db_session.add(
        StudentCartItem(
            tenant_id=student.tenant_id,
            student_id=student.id,
            product_id=product.id,
            quantity=1,
        )
    )
    await db_session.commit()
    repeated = await create_miniapp_order(
        db_session,
        payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert created.order.status == OrderStatus.ISSUED_TO_STUDENT
    assert len(created.items[0].issued_codes) == 1
    assert created.items[0].issued_codes[0] in {"RBX-ONE", "RBX-TWO"}
    assert repeated.items[0].issued_codes == created.items[0].issued_codes
    codes = (await db_session.scalars(select(ProductCode).order_by(ProductCode.code))).all()
    assert len(codes) == 2
    assert [code.status for code in codes].count(ProductCodeStatus.ISSUED) == 1
    await db_session.refresh(product)
    assert product.digital_codes_low_notified is True
    assert low_code_notifications == [1]
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    assert wallet is not None
    assert wallet.balance == 800
    assert await db_session.scalar(
        select(StudentCartItem.quantity).where(StudentCartItem.student_id == student.id)
    ) == 1


async def manual_digital_order(db_session, *, quantity=1):
    student = await seed_linked_student(db_session)
    product = Product(
        tenant_id=student.tenant_id, sku="MANUAL-ROBLOX", name="Roblox под заказ",
        price_astrocoins=200, fulfillment_type=ProductFulfillmentType.DIGITAL_MANUAL,
    )
    db_session.add(product)
    await db_session.commit()
    created = await create_miniapp_order(db_session, payload=MiniAppOrderCreate(
        max_user_id=53364725, tenant_slug="nizhniy-novgorod-partner-a",
        student_id=student.id,
        items=[MiniAppOrderItemCreate(product_id=product.id, quantity=quantity)],
        request_key="manual-electronic-001",
    ), default_tenant_slug="nizhniy-novgorod-partner-a")
    return student, product, created


async def digital_issuer(db_session, student, role=StaffRole.PARTNER_DIRECTOR):
    account = MaxAccount(max_user_id=88001, display_name="Директор")
    db_session.add(account)
    await db_session.flush()
    db_session.add(StaffRoleAssignment(
        tenant_id=student.tenant_id, account_id=account.id,
        role=role, status=AssignmentStatus.ACTIVE,
    ))
    await db_session.commit()
    return account


async def test_manual_digital_order_needs_no_codes_or_stock_and_issues_once(db_session):
    student, product, created = await manual_digital_order(db_session, quantity=2)
    assert created.order.status == OrderStatus.CREATED
    assert created.items[0].warehouse_id is None
    assert created.items[0].suggested_warehouse_id is None
    assert created.items[0].issued_codes == []
    assert created.balance_after == 600
    assert await db_session.scalar(select(StockMovement.id)) is None
    director = await digital_issuer(db_session, student)
    payload = MiniAppDigitalOrderIssue(
        max_user_id=director.max_user_id, tenant_slug="nizhniy-novgorod-partner-a",
        items=[MiniAppDigitalOrderItemIssue(order_item_id=created.items[0].id,
                                          codes=[" RBX-ONE ", "RBX-TWO"])],
    )
    result = await miniapp_service.issue_miniapp_digital_order(
        db_session, order_id=created.order.id, payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    assert result.order.status == OrderStatus.ISSUED_TO_STUDENT
    assert set(result.order.items[0].issued_codes) == {"RBX-ONE", "RBX-TWO"}
    repeated = await miniapp_service.issue_miniapp_digital_order(
        db_session, order_id=created.order.id, payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    assert repeated.order.status == OrderStatus.ISSUED_TO_STUDENT
    assert len(list(await db_session.scalars(select(ProductCode)))) == 2
    assert len(list(await db_session.scalars(select(AstrocoinLedgerEntry)))) == 1
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    assert wallet.balance == 600
    assert (await db_session.scalar(select(AuditLog).where(
        AuditLog.action == "miniapp_order.digital_issued",
    ))).payload["code_count"] == 2


async def test_manual_product_can_be_created_without_codes_or_warehouses(db_session):
    student = await seed_linked_student(db_session)
    director = await digital_issuer(db_session, student)
    product = await upsert_miniapp_product(db_session, payload=MiniAppProductUpsert(
        max_user_id=director.max_user_id, tenant_slug="nizhniy-novgorod-partner-a",
        name="Подписка под заказ", category_name="Электронные товары", price_astrocoins=200,
        fulfillment_type=ProductFulfillmentType.DIGITAL_MANUAL, inventories=[],
    ), default_tenant_slug="nizhniy-novgorod-partner-a")
    assert product.fulfillment_type == ProductFulfillmentType.DIGITAL_MANUAL
    assert product.available_quantity == 20
    assert product.warehouses == []
    assert product.total_code_count == 0


@pytest.mark.parametrize("field,value,expected", [
    ("steam_login", " player_one ", "player_one"),
    ("roblox_username", "Child_2026", "Child_2026"),
    ("phone", "+7 (999) 123-45-67", "+79991234567"),
])
async def test_order_recipient_required_snapshotted_and_idempotent(
    db_session, field, value, expected,
):
    student = await seed_linked_student(db_session)
    product = Product(tenant_id=student.tenant_id, sku="RECIPIENT", name="Электронный товар",
                      price_astrocoins=200, fulfillment_type=ProductFulfillmentType.DIGITAL_MANUAL,
                      recipient_field=field)
    db_session.add(product)
    await db_session.commit()
    args = dict(max_user_id=53364725, tenant_slug="nizhniy-novgorod-partner-a",
                student_id=student.id, request_key="recipient-order-001")
    async def purchase(value):
        return await create_miniapp_order(db_session, payload=MiniAppOrderCreate(**args, items=[
            MiniAppOrderItemCreate(product_id=product.id, quantity=1, recipient_value=value),
        ]), default_tenant_slug=args["tenant_slug"])
    for bad in [None, "", "https://example.org/person", "some account"]:
        with pytest.raises(MiniAppStoreError):
            await purchase(bad)
        assert await db_session.scalar(select(Order.id)) is None
        wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
        assert wallet.balance == 1000
    created = await purchase(value)
    assert created.balance_after == 800
    assert created.items[0].recipient_field == field
    assert created.items[0].recipient_value == expected
    # Later product edits cannot rewrite existing orders or break a safe retry.
    product.recipient_field = None
    await db_session.commit()
    repeated = await purchase(value)
    assert repeated.order.id == created.order.id
    assert repeated.items[0].recipient_field == field
    assert repeated.items[0].recipient_value == expected
    assert repeated.balance_after == 800
    with pytest.raises(MiniAppStoreError) as error:
        await purchase("79998887766" if field == "phone" else "other_account")
    assert error.value.status_code == 409


@pytest.mark.parametrize("codes", [[], [""], ["A", "B"], ["A" * 501]])
async def test_manual_digital_rejects_wrong_codes_without_issuing(db_session, codes):
    student, product, created = await manual_digital_order(db_session)
    director = await digital_issuer(db_session, student)
    with pytest.raises(MiniAppStoreError):
        await miniapp_service.issue_miniapp_digital_order(
            db_session, order_id=created.order.id,
            payload=MiniAppDigitalOrderIssue(max_user_id=director.max_user_id,
                tenant_slug="nizhniy-novgorod-partner-a",
                items=[MiniAppDigitalOrderItemIssue(
                    order_item_id=created.items[0].id, codes=codes)]),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )
    assert await db_session.scalar(select(ProductCode.id)) is None
    assert (await db_session.get(Order, created.order.id)).status == OrderStatus.CREATED


async def test_manual_digital_cancel_refunds_and_forbids_delivery(db_session):
    student, product, created = await manual_digital_order(db_session)
    director = await digital_issuer(db_session, student)
    await cancel_miniapp_order(db_session, order_id=created.order.id,
        payload=MiniAppOrderCancelCreate(max_user_id=director.max_user_id,
            tenant_slug="nizhniy-novgorod-partner-a", reason="Ошибка заказа"),
        default_tenant_slug="nizhniy-novgorod-partner-a")
    with pytest.raises(MiniAppStoreError, match="закрытому"):
        await miniapp_service.issue_miniapp_digital_order(db_session, order_id=created.order.id,
            payload=MiniAppDigitalOrderIssue(max_user_id=director.max_user_id,
                tenant_slug="nizhniy-novgorod-partner-a", items=[MiniAppDigitalOrderItemIssue(
                    order_item_id=created.items[0].id, codes=["RBX-ONE"])]),
            default_tenant_slug="nizhniy-novgorod-partner-a")
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    assert wallet.balance == 1000


@pytest.mark.parametrize("failure", ["duplicate", "wrong_item", "already_stored"])
async def test_manual_digital_rejects_reused_codes_and_foreign_items(db_session, failure):
    student, product, created = await manual_digital_order(db_session, quantity=2)
    director = await digital_issuer(db_session, student)
    codes = ["LOCAL-ONE", "LOCAL-TWO"]
    item_id = created.items[0].id
    if failure == "duplicate":
        codes = ["LOCAL-ONE", "LOCAL-ONE"]
    elif failure == "wrong_item":
        item_id = uuid4()
    else:
        db_session.add(ProductCode(tenant_id=student.tenant_id, product_id=product.id,
                                   code="LOCAL-ONE"))
        await db_session.commit()
    with pytest.raises(MiniAppStoreError):
        await miniapp_service.issue_miniapp_digital_order(db_session, order_id=created.order.id,
            payload=MiniAppDigitalOrderIssue(max_user_id=director.max_user_id,
                tenant_slug="nizhniy-novgorod-partner-a", items=[MiniAppDigitalOrderItemIssue(
                    order_item_id=item_id, codes=codes)]),
            default_tenant_slug="nizhniy-novgorod-partner-a")
    assert (await db_session.get(Order, created.order.id)).status == OrderStatus.CREATED
    assert await db_session.scalar(select(ProductCode.id).where(
        ProductCode.status == ProductCodeStatus.ISSUED,
    )) is None


@pytest.mark.parametrize("role", [StaffRole.TEACHER, StaffRole.CURATOR])
async def test_manual_digital_issue_is_limited_to_director_and_admin(db_session, role):
    student, product, created = await manual_digital_order(db_session)
    account = await digital_issuer(db_session, student, role)
    with pytest.raises(MiniAppStoreError) as denied:
        await miniapp_service.issue_miniapp_digital_order(db_session, order_id=created.order.id,
            payload=MiniAppDigitalOrderIssue(max_user_id=account.max_user_id,
                tenant_slug="nizhniy-novgorod-partner-a", items=[MiniAppDigitalOrderItemIssue(
                    order_item_id=created.items[0].id, codes=["RBX-ONE"])]),
            default_tenant_slug="nizhniy-novgorod-partner-a")
    assert denied.value.status_code == 403


async def test_digital_and_warehouse_products_require_separate_orders(db_session) -> None:
    student = await seed_linked_student(db_session)
    physical_product, _ = await seed_product(db_session, student)
    digital_product = Product(
        tenant_id=student.tenant_id,
        category_id=physical_product.category_id,
        sku="DIGITAL-1",
        name="Цифровой код",
        price_astrocoins=100,
        fulfillment_type=ProductFulfillmentType.DIGITAL_CODE,
    )
    db_session.add(digital_product)
    await db_session.flush()
    db_session.add(
        ProductCode(
            tenant_id=student.tenant_id,
            product_id=digital_product.id,
            code="DIGITAL-CODE-1",
        )
    )
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="отдельными заказами"):
        await create_miniapp_order(
            db_session,
            payload=MiniAppOrderCreate(
                max_user_id=53364725,
                tenant_slug="nizhniy-novgorod-partner-a",
                student_id=student.id,
                items=[
                    MiniAppOrderItemCreate(product_id=physical_product.id, quantity=1),
                    MiniAppOrderItemCreate(product_id=digital_product.id, quantity=1),
                ],
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )


async def test_admin_history_is_limited_to_selected_tenant(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await db_session.scalar(
        select(MaxAccount).where(MaxAccount.max_user_id == 53364725)
    )
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    db_session.add_all(
        [
            AuditLog(
                tenant_id=student.tenant_id,
                actor_account_id=account.id,
                action="product.updated",
                entity_type="product",
                payload={"name": "Тестовый товар"},
            ),
            AuditLog(
                tenant_id=student.tenant_id,
                action="amocrm.students_synced",
                entity_type="student",
                payload={"lead_ids": ["1"], "incomplete_leads": {}},
            ),
        ]
    )
    await db_session.commit()

    actions = await list_miniapp_admin_history(
        db_session,
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        kind="actions",
    )
    amocrm = await list_miniapp_admin_history(
        db_session,
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        kind="amocrm",
    )

    action_names = [entry.action for entry in actions.entries]
    assert "product.updated" in action_names
    assert "amocrm.students_synced" not in action_names
    assert [entry.action for entry in amocrm.entries] == ["amocrm.students_synced"]


async def test_city_number_resolves_old_audit_and_ledger_without_rewriting_them(db_session):
    student = await seed_linked_student(db_session)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)
    order = Order(
        tenant_id=student.tenant_id, student_id=student.id, order_number=18,
        status=OrderStatus.ISSUED_TO_STUDENT, total_astrocoins=120,
    )
    db_session.add(order)
    await db_session.flush()
    legacy = AuditLog(
        tenant_id=student.tenant_id, actor_account_id=account.id, entity_type="order",
        action="miniapp_order.created", entity_id=str(order.id), payload={"order_number": 18},
    )
    db_session.add(legacy)
    await db_session.commit()
    entries = await list_miniapp_admin_history(
        db_session, max_user_id=account.max_user_id, tenant_slug="nizhniy-novgorod-partner-a",
        q="№1010018",
    )
    assert [row.payload["public_number"] for row in entries.entries] == ["1010018"]
    assert legacy.payload == {"order_number": 18}
    entry = AstrocoinLedgerEntry(
        id=uuid4(), tenant_id=student.tenant_id, student_id=student.id,
        direction=LedgerDirection.DEBIT, category=LedgerCategory.PURCHASE,
        idempotency_key=f"order:{order.id}:debit", reason="Покупка в магазине, заказ №18",
        amount=120, created_at=order.created_at,
    )
    ledger = await miniapp_service._ledger_rows(db_session, student.tenant_id, [entry])
    assert ledger[0].reason.endswith("№1010018")
    assert entry.reason.endswith("№18")


@pytest.mark.parametrize("status", [OrderStatus.ISSUED_TO_STUDENT, OrderStatus.CANCELLED])
async def test_order_number_continues_with_empty_queue_in_each_city(db_session, status) -> None:
    student = await seed_linked_student(db_session)
    product, _ = await seed_product(db_session, student)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)
    school = await db_session.get(Tenant, student.tenant_id)
    other_school, other_student = await seed_second_city_student(
        db_session, source_tenant=school, account=account,
    )
    for tenant, child, number in [(school, student, 18), (other_school, other_student, 91)]:
        db_session.add(Order(
            tenant_id=tenant.id,
            student_id=child.id,
            order_number=number,
            status=status,
            total_astrocoins=120,
        ))
    await db_session.commit()

    summary = await get_miniapp_ops_summary(
        db_session, max_user_id=account.max_user_id, tenant_slug=school.slug,
    )
    assert summary.open_orders == 0
    result = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=account.max_user_id,
            tenant_slug=school.slug,
            student_id=student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
        ),
        default_tenant_slug=school.slug,
    )
    assert result.order.order_number == 19
    assert result.order.public_number == "1010019"
    session = await miniapp_service.get_miniapp_session(
        db_session, max_user_id=account.max_user_id, tenant_slug=school.slug,
    )
    saved = next(order for order in session.orders if order.id == result.order.id)
    assert saved.order_number == 19
    assert saved.public_number == result.order.public_number


async def test_repeated_order_request_does_not_debit_twice(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    payload = MiniAppOrderCreate(
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        student_id=student.id,
        items=[MiniAppOrderItemCreate(product_id=product.id, quantity=2)],
        request_key="order-request-0001",
    )

    first = await create_miniapp_order(
        db_session,
        payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    repeated = await create_miniapp_order(
        db_session,
        payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    await db_session.refresh(inventory)
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    orders = (await db_session.scalars(select(Order))).all()
    entries = (await db_session.scalars(select(AstrocoinLedgerEntry))).all()
    assert repeated.order.id == first.order.id
    assert wallet is not None
    assert wallet.balance == 760
    assert inventory.reserved_quantity == 2
    assert len(orders) == 1
    assert len(entries) == 1


async def test_admin_can_save_personal_default_warehouse(db_session) -> None:
    student = await seed_linked_student(db_session)
    _product, inventory = await seed_product(db_session, student)
    account = await db_session.scalar(
        select(MaxAccount).where(MaxAccount.max_user_id == 53364725)
    )
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    preference = await set_miniapp_warehouse_preference(
        db_session,
        payload=MiniAppWarehousePreferenceUpdate(
            max_user_id=account.max_user_id,
            tenant_slug="nizhniy-novgorod-partner-a",
            warehouse_id=inventory.warehouse_id,
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert preference.warehouse_id == inventory.warehouse_id


async def test_staff_without_student_link_cannot_place_order(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, _inventory = await seed_product(db_session, student)
    staff_account = MaxAccount(max_user_id=90000001, display_name="Сотрудник")
    db_session.add(staff_account)
    await db_session.flush()
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=staff_account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="только ученикам и родителям"):
        await create_miniapp_order(
            db_session,
            payload=MiniAppOrderCreate(
                max_user_id=staff_account.max_user_id,
                tenant_slug="nizhniy-novgorod-partner-a",
                student_id=student.id,
                items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )


async def test_ops_summary_reports_open_orders_and_low_stock(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, _inventory = await seed_product(db_session, student)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    account.display_name = "Олейник Д"
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    created = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_id=student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=2)],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    summary = await get_miniapp_ops_summary(
        db_session,
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        low_stock_threshold=3,
    )

    assert summary.staff_role == StaffRole.ADMIN
    assert summary.total_orders == 1
    assert summary.open_orders == 1
    assert summary.pending_issue_orders == 0
    assert summary.order_statuses[0].status == OrderStatus.RESERVED
    assert summary.order_statuses[0].count == 1
    assert summary.recent_open_orders[0].id == created.order.id
    assert summary.recent_open_orders[0].items[0].product_name == product.name
    assert len(summary.low_stock) == 1
    assert summary.low_stock[0].available_quantity == 3
    assert summary.total_stock_quantity == 5
    assert summary.total_reserved_quantity == 2


async def test_director_ops_summary_excludes_orders_from_other_venues(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, _inventory = await seed_product(db_session, student)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    assignment = StaffRoleAssignment(
        tenant_id=student.tenant_id,
        account_id=account.id,
        role=StaffRole.PARTNER_DIRECTOR,
        status=AssignmentStatus.ACTIVE,
    )
    other_venue = Venue(
        tenant_id=student.tenant_id,
        slug="other-venue",
        name="Другая площадка",
    )
    db_session.add_all([assignment, other_venue])
    await db_session.flush()
    db_session.add(StaffVenueScope(assignment_id=assignment.id, venue_id=student.venue_id))
    other_student = Student(
        tenant_id=student.tenant_id,
        venue_id=other_venue.id,
        student_access_code="other-venue-student",
        first_name="Чужой",
        last_name="Ученик",
        venue_name=other_venue.name,
    )
    db_session.add(other_student)
    await db_session.flush()
    db_session.add(
        Order(
            tenant_id=student.tenant_id,
            student_id=other_student.id,
            order_number=999,
            status=OrderStatus.RESERVED,
            total_astrocoins=product.price_astrocoins,
            venue_name=other_venue.name,
        )
    )
    await db_session.commit()

    await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_id=student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    summary = await get_miniapp_ops_summary(
        db_session,
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert summary.staff_role == StaffRole.PARTNER_DIRECTOR
    assert summary.total_orders == 1
    assert len(summary.recent_open_orders) == 1
    assert summary.recent_open_orders[0].student_id == student.id


@pytest.mark.parametrize(
    "initial_status",
    [OrderStatus.CREATED, OrderStatus.RESERVED, OrderStatus.PROBLEM],
)
async def test_admin_assigns_order_warehouse_after_checkout(
    db_session,
    initial_status: OrderStatus,
) -> None:
    student = await seed_linked_student(db_session)
    product, venue_inventory = await seed_product(db_session, student)
    common_warehouse = Warehouse(
        tenant_id=student.tenant_id,
        slug="common",
        name="Общий склад",
        warehouse_type=WarehouseType.COMMON,
    )
    db_session.add(common_warehouse)
    await db_session.flush()
    common_inventory = WarehouseInventory(
        tenant_id=student.tenant_id,
        warehouse_id=common_warehouse.id,
        product_id=product.id,
        available_quantity=5,
    )
    db_session.add(common_inventory)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    created = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_id=student.id,
            items=[
                MiniAppOrderItemCreate(
                    product_id=product.id,
                    warehouse_id=common_warehouse.id,
                    quantity=3,
                )
            ],
            comment="MAX mini app",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert created.items[0].warehouse_name is None
    await db_session.refresh(common_inventory)
    await db_session.refresh(venue_inventory)
    assert common_inventory.reserved_quantity == 0
    assert venue_inventory.reserved_quantity == 3

    order = await db_session.get(Order, created.order.id)
    assert order is not None
    order.status = initial_status
    await db_session.commit()

    assigned = await assign_miniapp_order_warehouses(
        db_session,
        order_id=created.order.id,
        payload=MiniAppOrderWarehouseAssignmentCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            items=[
                MiniAppOrderWarehouseAssignmentItem(
                    product_id=product.id,
                    warehouse_id=common_warehouse.id,
                )
            ],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert assigned.order.items[0].warehouse_name == "Общий склад"
    assert assigned.order.status == OrderStatus.AWAITING_DELIVERY
    await db_session.refresh(common_inventory)
    await db_session.refresh(venue_inventory)
    assert common_inventory.reserved_quantity == 3
    assert venue_inventory.reserved_quantity == 0


@pytest.mark.parametrize("reason", ["Передумали", "Товар закончился"])
async def test_cancel_order_releases_stock_and_refunds_wallet(db_session, reason) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    second_warehouse = Warehouse(
        tenant_id=student.tenant_id,
        slug="other-warehouse",
        name="Другой склад",
        warehouse_type=WarehouseType.COMMON,
    )
    db_session.add(second_warehouse)
    await db_session.flush()
    other_inventory = WarehouseInventory(
        tenant_id=student.tenant_id,
        warehouse_id=second_warehouse.id,
        product_id=product.id,
        available_quantity=7,
    )
    db_session.add(other_inventory)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()
    created = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_id=student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=2)],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    cancelled = await cancel_miniapp_order(
        db_session,
        order_id=created.order.id,
        payload=MiniAppOrderCancelCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            reason=reason,
            out_of_stock_product_id=product.id if reason == "Товар закончился" else None,
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    await db_session.refresh(inventory)
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    entries = (await db_session.scalars(select(AstrocoinLedgerEntry))).all()
    assert cancelled.order.status == OrderStatus.CANCELLED
    assert cancelled.balance_after == 1000
    assert wallet is not None
    assert wallet.balance == 1000
    assert inventory.reserved_quantity == 0
    assert inventory.available_quantity == 5
    await db_session.refresh(other_inventory)
    assert other_inventory.available_quantity == 7
    assert [entry.direction for entry in entries] == [
        LedgerDirection.DEBIT,
        LedgerDirection.REVERSAL,
    ]


async def test_parent_cannot_cancel_after_warehouse_is_confirmed(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, _inventory = await seed_product(db_session, student)
    created = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_id=student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=1)],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    admin = MaxAccount(max_user_id=90000001, display_name="Администратор")
    db_session.add(admin)
    await db_session.flush()
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=admin.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()
    inventory = await db_session.scalar(
        select(WarehouseInventory).where(WarehouseInventory.product_id == product.id)
    )
    assert inventory is not None
    await assign_miniapp_order_warehouses(
        db_session,
        order_id=created.order.id,
        payload=MiniAppOrderWarehouseAssignmentCreate(
            max_user_id=admin.max_user_id,
            tenant_slug="nizhniy-novgorod-partner-a",
            items=[
                MiniAppOrderWarehouseAssignmentItem(
                    product_id=product.id,
                    warehouse_id=inventory.warehouse_id,
                )
            ],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    with pytest.raises(MiniAppStoreError, match="только администратор или директор"):
        await cancel_miniapp_order(
            db_session,
            order_id=created.order.id,
            payload=MiniAppOrderCancelCreate(
                max_user_id=53364725,
                tenant_slug="nizhniy-novgorod-partner-a",
                reason="Передумали",
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )


async def test_staff_completes_physical_order_workflow(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    account.display_name = "Олейник Д"
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.TEACHER,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()
    created = await create_miniapp_order(
        db_session,
        payload=MiniAppOrderCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_id=student.id,
            items=[MiniAppOrderItemCreate(product_id=product.id, quantity=2)],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()
    assigned = await assign_miniapp_order_warehouses(
        db_session,
        order_id=created.order.id,
        payload=MiniAppOrderWarehouseAssignmentCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            items=[
                MiniAppOrderWarehouseAssignmentItem(
                    product_id=product.id,
                    warehouse_id=inventory.warehouse_id,
                )
            ],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    with pytest.raises(MiniAppStoreError, match="подтвердите сборку"):
        await mark_miniapp_order_delivered_to_venue(
            db_session,
            order_id=created.order.id,
            payload=MiniAppOrderActionCreate(
                max_user_id=53364725,
                tenant_slug="nizhniy-novgorod-partner-a",
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )

    assigned_item = await db_session.get(OrderItem, assigned.order.items[0].id)
    assert assigned_item is not None
    assigned_warehouse_id = assigned_item.warehouse_id
    assigned_item.warehouse_id = None
    await db_session.commit()
    with pytest.raises(MiniAppStoreError, match="подтвердите склад"):
        await set_miniapp_order_items_picked(
            db_session,
            payload=MiniAppOrderItemPickBatchUpdate(
                max_user_id=53364725,
                tenant_slug="nizhniy-novgorod-partner-a",
                items=[
                    MiniAppOrderItemPickBatchItem(
                        order_id=created.order.id,
                        order_item_id=assigned.order.items[0].id,
                        is_picked=True,
                    )
                ],
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )
    assigned_item.warehouse_id = assigned_warehouse_id
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="Позиция заказа не найдена"):
        await set_miniapp_order_items_picked(
            db_session,
            payload=MiniAppOrderItemPickBatchUpdate(
                max_user_id=53364725,
                tenant_slug="nizhniy-novgorod-partner-a",
                items=[
                    MiniAppOrderItemPickBatchItem(
                        order_id=created.order.id,
                        order_item_id=assigned.order.items[0].id,
                        is_picked=True,
                    ),
                    MiniAppOrderItemPickBatchItem(
                        order_id=created.order.id,
                        order_item_id=uuid4(),
                        is_picked=True,
                    ),
                ],
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )
    unchanged_item = await db_session.get(OrderItem, assigned.order.items[0].id)
    assert unchanged_item is not None
    assert unchanged_item.is_picked is False

    picked = await set_miniapp_order_items_picked(
        db_session,
        payload=MiniAppOrderItemPickBatchUpdate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            items=[
                MiniAppOrderItemPickBatchItem(
                    order_id=created.order.id,
                    order_item_id=assigned.order.items[0].id,
                    is_picked=True,
                )
            ],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    assert picked.updated_items == 1
    picked_item = await db_session.get(OrderItem, assigned.order.items[0].id)
    assert picked_item is not None
    assert picked_item.is_picked is True

    delivered = await mark_miniapp_order_delivered_to_venue(
        db_session,
        order_id=created.order.id,
        payload=MiniAppOrderActionCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    assert delivered.order.status == OrderStatus.DELIVERED_TO_VENUE

    with pytest.raises(MiniAppStoreError, match="только до доставки"):
        await set_miniapp_order_items_picked(
            db_session,
            payload=MiniAppOrderItemPickBatchUpdate(
                max_user_id=53364725,
                tenant_slug="nizhniy-novgorod-partner-a",
                items=[
                    MiniAppOrderItemPickBatchItem(
                        order_id=created.order.id,
                        order_item_id=assigned.order.items[0].id,
                        is_picked=False,
                    )
                ],
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )

    transferred = await miniapp_service.transfer_miniapp_order_to_teacher(
        db_session,
        order_id=created.order.id,
        payload=MiniAppOrderActionCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    assert transferred.order.status == OrderStatus.TRANSFERRED_TO_TEACHER

    issued = await issue_miniapp_order(
        db_session,
        order_id=created.order.id,
        payload=MiniAppOrderActionCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            comment="Выдано на уроке",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    await db_session.refresh(inventory)
    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    assert issued.order.status == OrderStatus.ISSUED_TO_STUDENT
    assert issued.balance_after is None
    assert wallet is not None
    assert wallet.balance == 760
    assert inventory.reserved_quantity == 0
    assert inventory.available_quantity == 3
    assert inventory.issued_quantity == 2


async def test_staff_can_accrue_astrocoins_from_miniapp(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    account.display_name = "Олейник Д"
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.TEACHER,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    result = await accrue_miniapp_astrocoins(
        db_session,
        payload=MiniAppAccrualCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            student_ids=[student.id],
            amount=75,
            reason="За проект на уроке",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    entries = (
        await db_session.scalars(
            select(AstrocoinLedgerEntry).where(
                AstrocoinLedgerEntry.direction == LedgerDirection.CREDIT
            )
        )
    ).all()
    assert result.credited_students == 1
    assert result.total_astrocoins == 75
    assert wallet is not None
    assert wallet.balance == 1075
    assert len(entries) == 1


@pytest.mark.parametrize("recipient_count", [1, 101])
async def test_repeated_accrual_request_does_not_credit_twice(
    db_session, recipient_count
) -> None:
    student = await seed_linked_student(db_session)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    account.display_name = student.teacher_name
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.TEACHER,
            status=AssignmentStatus.ACTIVE,
        )
    )
    classmates = [
        Student(
            tenant_id=student.tenant_id,
            first_name=f"Ученик {index}",
            teacher_name=student.teacher_name,
            student_access_code=f"accrual-student-{index}",
        )
        for index in range(1, recipient_count)
    ]
    db_session.add_all(classmates)
    await db_session.commit()
    student_ids = [student.id, *(classmate.id for classmate in classmates)]
    payload = MiniAppAccrualCreate(
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        student_ids=student_ids,
        amount=75,
        reason="За проект на уроке",
        request_key="accrual-request-0001",
    )

    await accrue_miniapp_astrocoins(
        db_session,
        payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    repeated = await accrue_miniapp_astrocoins(
        db_session,
        payload=payload,
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    wallet = await db_session.scalar(select(Wallet).where(Wallet.student_id == student.id))
    entries = (
        await db_session.scalars(
            select(AstrocoinLedgerEntry).where(
                AstrocoinLedgerEntry.direction == LedgerDirection.CREDIT
            )
        )
    ).all()
    assert repeated.credited_students == recipient_count
    assert repeated.total_astrocoins == 75 * recipient_count
    assert wallet is not None
    assert wallet.balance == 1075
    assert {entry.student_id for entry in entries} == set(student_ids)
    assert len(entries) == recipient_count


async def test_admin_can_adjust_inventory_and_write_stock_movement(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    result = await adjust_miniapp_inventory(
        db_session,
        payload=MiniAppInventoryAdjustmentCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            product_id=product.id,
            warehouse_id=inventory.warehouse_id,
            available_quantity=8,
            comment="Ручная инвентаризация",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    await db_session.refresh(inventory)
    movement = await db_session.scalar(select(StockMovement))
    assert result.stock_quantity == 8
    assert result.available_quantity == 8
    assert inventory.available_quantity == 8
    assert movement is not None
    assert movement.movement_type == StockMovementType.ADJUSTMENT
    assert movement.quantity == 3
    assert movement.to_warehouse_id == inventory.warehouse_id


async def test_inventory_adjustment_rejects_quantity_below_reserved(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    inventory.reserved_quantity = 3
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="меньше резерва"):
        await adjust_miniapp_inventory(
            db_session,
            payload=MiniAppInventoryAdjustmentCreate(
                max_user_id=53364725,
                tenant_slug="nizhniy-novgorod-partner-a",
                product_id=product.id,
                warehouse_id=inventory.warehouse_id,
                available_quantity=2,
            ),
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )


async def test_admin_can_transfer_inventory_between_warehouses(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, source_inventory = await seed_product(db_session, student)
    target_warehouse = Warehouse(
        tenant_id=student.tenant_id,
        slug="common",
        name="Общий склад",
        warehouse_type=WarehouseType.COMMON,
    )
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    db_session.add(target_warehouse)
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    result = await transfer_miniapp_inventory(
        db_session,
        payload=MiniAppInventoryTransferCreate(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            product_id=product.id,
            from_warehouse_id=source_inventory.warehouse_id,
            to_warehouse_id=target_warehouse.id,
            quantity=2,
            comment="Перемещение в общий склад",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    await db_session.refresh(source_inventory)
    target_inventory = await db_session.scalar(
        select(WarehouseInventory).where(
            WarehouseInventory.warehouse_id == target_warehouse.id,
            WarehouseInventory.product_id == product.id,
        )
    )
    movement = await db_session.scalar(
        select(StockMovement).where(StockMovement.movement_type == StockMovementType.TRANSFER)
    )
    assert result.quantity == 2
    assert result.from_stock_quantity == 3
    assert result.to_stock_quantity == 2
    assert source_inventory.available_quantity == 3
    assert target_inventory is not None
    assert target_inventory.available_quantity == 2
    assert movement is not None
    assert movement.from_warehouse_id == source_inventory.warehouse_id
    assert movement.to_warehouse_id == target_warehouse.id


async def test_admin_can_create_and_update_warehouse_from_miniapp(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    await db_session.commit()

    created = await upsert_miniapp_warehouse(
        db_session,
        payload=MiniAppWarehouseUpsert(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            name="Новый склад",
            address="Поставщик",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    updated = await upsert_miniapp_warehouse(
        db_session,
        payload=MiniAppWarehouseUpsert(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            warehouse_id=created.id,
            name="Новый склад 2",
            address="Партнер",
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    warehouse = await db_session.scalar(select(Warehouse).where(Warehouse.id == created.id))
    assert created.slug == "новый-склад"
    assert updated.name == "Новый склад 2"
    assert updated.slug == "новый-склад"
    assert updated.warehouse_type == WarehouseType.COMMON
    assert warehouse is not None
    assert warehouse.address == "Партнер"


async def test_admin_can_create_and_update_product_from_miniapp(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await db_session.scalar(select(MaxAccount).where(MaxAccount.max_user_id == 53364725))
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    first_warehouse = Warehouse(
        tenant_id=student.tenant_id,
        slug="main-stock",
        name="Основной склад",
        warehouse_type=WarehouseType.COMMON,
    )
    second_warehouse = Warehouse(
        tenant_id=student.tenant_id,
        slug="reserve-stock",
        name="Резервный склад",
        warehouse_type=WarehouseType.COMMON,
    )
    db_session.add_all([first_warehouse, second_warehouse])
    await db_session.commit()

    created = await upsert_miniapp_product(
        db_session,
        payload=MiniAppProductUpsert(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            sku="7",
            name="Книга Python",
            category_name="Книги",
            price_astrocoins=500,
            description="Подарочная книга",
            inventories=[
                MiniAppProductInventoryWrite(
                    warehouse_id=first_warehouse.id,
                    stock_quantity=12,
                ),
                MiniAppProductInventoryWrite(
                    warehouse_id=second_warehouse.id,
                    stock_quantity=4,
                ),
            ],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )
    updated = await upsert_miniapp_product(
        db_session,
        payload=MiniAppProductUpsert(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            product_id=created.id,
            name="Книга Python 2",
            category_name="Книги",
            price_astrocoins=650,
            status=ProductStatus.HIDDEN,
            inventories=[
                MiniAppProductInventoryWrite(
                    warehouse_id=second_warehouse.id,
                    stock_quantity=14,
                )
            ],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    product = await db_session.scalar(select(Product).where(Product.id == created.id))
    category = await db_session.scalar(
        select(ProductCategory).where(ProductCategory.name == "Книги")
    )
    assert created.sku == "7"
    assert created.category_name == "Книги"
    assert updated.name == "Книга Python 2"
    assert updated.price_astrocoins == 650
    assert updated.status == ProductStatus.HIDDEN
    assert updated.available_quantity == 14
    assert [warehouse.warehouse_name for warehouse in updated.warehouses] == [
        "Резервный склад"
    ]
    assert product is not None
    assert product.sku == "7"
    assert product.status == ProductStatus.HIDDEN
    assert category is not None

    inventory_rows = (
        await db_session.scalars(
            select(WarehouseInventory)
            .where(WarehouseInventory.product_id == created.id)
            .order_by(WarehouseInventory.warehouse_id)
        )
    ).all()
    inventory_by_warehouse = {row.warehouse_id: row for row in inventory_rows}
    assert inventory_by_warehouse[first_warehouse.id].available_quantity == 0
    assert inventory_by_warehouse[first_warehouse.id].is_active is False
    assert inventory_by_warehouse[second_warehouse.id].available_quantity == 14
    assert inventory_by_warehouse[second_warehouse.id].is_active is True

    public_catalog = await list_miniapp_catalog(
        db_session,
        tenant_slug="nizhniy-novgorod-partner-a",
        max_user_id=53364725,
    )
    assert created.id not in {item.id for item in public_catalog.products}

    with pytest.raises(MiniAppStoreError):
        await list_miniapp_catalog(
            db_session,
            tenant_slug="nizhniy-novgorod-partner-a",
            max_user_id=999999999,
            include_inactive=True,
        )

    admin_catalog = await list_miniapp_catalog(
        db_session,
        tenant_slug="nizhniy-novgorod-partner-a",
        max_user_id=53364725,
        include_inactive=True,
    )
    assert created.id in {item.id for item in admin_catalog.products}


async def test_product_upsert_reuses_semantically_matching_category(db_session) -> None:
    student = await seed_linked_student(db_session)
    account = await db_session.scalar(
        select(MaxAccount).where(MaxAccount.max_user_id == 53364725)
    )
    assert account is not None
    db_session.add(
        StaffRoleAssignment(
            tenant_id=student.tenant_id,
            account_id=account.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )
    category = ProductCategory(
        tenant_id=student.tenant_id,
        slug="kruzhki-butylki",
        name="Кружки/бутылки",
    )
    warehouse = Warehouse(
        tenant_id=student.tenant_id,
        slug="main-stock",
        name="Основной склад",
        warehouse_type=WarehouseType.COMMON,
    )
    db_session.add_all([category, warehouse])
    await db_session.commit()

    created = await upsert_miniapp_product(
        db_session,
        payload=MiniAppProductUpsert(
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            name="Бутылка",
            category_name="Кружки / бутылки",
            category_slug="кружки-бутылки",
            price_astrocoins=250,
            inventories=[
                MiniAppProductInventoryWrite(
                    warehouse_id=warehouse.id,
                    stock_quantity=3,
                )
            ],
        ),
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    categories = list(await db_session.scalars(select(ProductCategory)))
    product = await db_session.get(Product, created.id)
    assert len(categories) == 1
    assert categories[0].name == "Кружки / бутылки"
    assert product is not None
    assert product.category_id == category.id


async def test_admin_can_delete_unused_product_and_related_drafts(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    await grant_store_admin(db_session, tenant_id=student.tenant_id)
    product.photo_url = "https://algo.test/media/products/deleted.png"
    product.fulfillment_type = ProductFulfillmentType.DIGITAL_CODE
    inventory.available_quantity = 0
    db_session.add_all(
        [
            ProductCode(
                tenant_id=student.tenant_id,
                product_id=product.id,
                code="UNUSED-CODE",
                status=ProductCodeStatus.AVAILABLE,
            ),
            StudentCartItem(
                tenant_id=student.tenant_id,
                student_id=student.id,
                product_id=product.id,
                quantity=1,
            ),
        ]
    )
    await db_session.commit()

    photo_urls = await delete_miniapp_product(
        db_session,
        product_id=product.id,
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert photo_urls == ("https://algo.test/media/products/deleted.png", None, None)
    assert await db_session.scalar(select(Product).where(Product.id == product.id)) is None
    assert await db_session.scalar(
        select(WarehouseInventory).where(WarehouseInventory.product_id == product.id)
    ) is None
    assert await db_session.scalar(
        select(StudentCartItem).where(StudentCartItem.product_id == product.id)
    ) is None
    assert await db_session.scalar(
        select(ProductCode).where(ProductCode.product_id == product.id)
    ) is None
    assert await db_session.scalar(
        select(AuditLog).where(AuditLog.action == "product.deleted")
    ) is not None


async def test_product_delete_removes_stock_and_movement_history(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)
    db_session.add(
        StockMovement(
            tenant_id=student.tenant_id,
            product_id=product.id,
            to_warehouse_id=inventory.warehouse_id,
            actor_account_id=account.id,
            movement_type=StockMovementType.ADJUSTMENT,
            quantity=5,
            comment="Первичное поступление",
        )
    )
    await db_session.commit()

    await delete_miniapp_product(
        db_session,
        product_id=product.id,
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert await db_session.scalar(select(Product).where(Product.id == product.id)) is None
    assert await db_session.scalar(
        select(WarehouseInventory).where(WarehouseInventory.product_id == product.id)
    ) is None
    assert await db_session.scalar(
        select(StockMovement).where(StockMovement.product_id == product.id)
    ) is None


async def test_product_delete_rejects_order_history(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, _inventory = await seed_product(db_session, student)
    await grant_store_admin(db_session, tenant_id=student.tenant_id)

    order = Order(
        tenant_id=student.tenant_id,
        student_id=student.id,
        order_number=101,
        status=OrderStatus.RESERVED,
        total_astrocoins=120,
    )
    db_session.add(order)
    await db_session.flush()
    db_session.add(
        OrderItem(
            tenant_id=student.tenant_id,
            order_id=order.id,
            product_id=product.id,
            quantity=1,
            unit_price_astrocoins=120,
            total_price_astrocoins=120,
        )
    )
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="есть в заказах"):
        await delete_miniapp_product(
            db_session,
            product_id=product.id,
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )

    assert await db_session.scalar(select(Product).where(Product.id == product.id)) is not None


async def test_admin_can_delete_empty_warehouse_and_default_preference(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)
    inventory.available_quantity = 0
    db_session.add(
        StaffWarehousePreference(
            tenant_id=student.tenant_id,
            account_id=account.id,
            warehouse_id=inventory.warehouse_id,
        )
    )
    await db_session.commit()

    await delete_miniapp_warehouse(
        db_session,
        warehouse_id=inventory.warehouse_id,
        max_user_id=53364725,
        tenant_slug="nizhniy-novgorod-partner-a",
        default_tenant_slug="nizhniy-novgorod-partner-a",
    )

    assert await db_session.scalar(
        select(Warehouse).where(Warehouse.id == inventory.warehouse_id)
    ) is None
    assert await db_session.scalar(
        select(WarehouseInventory).where(WarehouseInventory.warehouse_id == inventory.warehouse_id)
    ) is None
    assert await db_session.scalar(
        select(StaffWarehousePreference).where(
            StaffWarehousePreference.warehouse_id == inventory.warehouse_id
        )
    ) is None
    assert await db_session.scalar(select(Product).where(Product.id == product.id)) is not None
    assert await db_session.scalar(
        select(AuditLog).where(AuditLog.action == "warehouse.deleted")
    ) is not None


async def test_warehouse_delete_rejects_stock_and_movement_history(db_session) -> None:
    student = await seed_linked_student(db_session)
    product, inventory = await seed_product(db_session, student)
    account = await grant_store_admin(db_session, tenant_id=student.tenant_id)

    with pytest.raises(MiniAppStoreError, match="числится 5 шт"):
        await delete_miniapp_warehouse(
            db_session,
            warehouse_id=inventory.warehouse_id,
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )

    inventory.available_quantity = 0
    db_session.add(
        StockMovement(
            tenant_id=student.tenant_id,
            product_id=product.id,
            to_warehouse_id=inventory.warehouse_id,
            actor_account_id=account.id,
            movement_type=StockMovementType.INITIAL,
            quantity=5,
        )
    )
    await db_session.commit()

    with pytest.raises(MiniAppStoreError, match="историей движения товаров"):
        await delete_miniapp_warehouse(
            db_session,
            warehouse_id=inventory.warehouse_id,
            max_user_id=53364725,
            tenant_slug="nizhniy-novgorod-partner-a",
            default_tenant_slug="nizhniy-novgorod-partner-a",
        )
