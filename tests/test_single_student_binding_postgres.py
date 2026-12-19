"""Opt-in concurrency checks in an explicitly isolated PostgreSQL database."""

import asyncio
import os

import pytest
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.base  # noqa: F401
from app.models.base import Base
from app.models.enums import StudentAccessRole, StudentAccessStatus
from app.models.store import Order, OrderNotification, WarehouseInventory
from app.models.student import AstrocoinLedgerEntry, Student, StudentAccessLink, Wallet
from app.models.tenant import City, Partner, Tenant
from app.schemas.access import StudentInvitationLinkCreate
from app.schemas.miniapp import MiniAppOrderCreate, MiniAppOrderItemCreate
from app.services import max_notifications, miniapp
from app.services.access import AccessServiceError, create_invited_student_access_link
from app.services.student_invitations import issue_teacher_student_invitation_token
from tests.test_miniapp_store import seed_linked_student, seed_product


@pytest.fixture
async def postgres_sessions():
    configured = os.environ.get("BINDING_TEST_DATABASE_URL")
    if not configured:
        pytest.skip("BINDING_TEST_DATABASE_URL must name an isolated test database")
    url = make_url(configured)
    assert url.drivername == "postgresql+asyncpg"
    assert (url.database or "").startswith("algo_max_binding_test_")
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield factory
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest.fixture
async def postgres_bindings(postgres_sessions):
    factory = postgres_sessions
    async with factory() as db:
        city = City(slug="binding-test", name="Test")
        partner = Partner(slug="binding-test", name="Test")
        db.add_all([city, partner])
        await db.flush()
        tenant = Tenant(city_id=city.id, partner_id=partner.id, slug="binding-test", name="Test")
        db.add(tenant)
        await db.flush()
        pupils = [Student(tenant_id=tenant.id, student_access_code=f"test-{i}", first_name=f"{i}")
                  for i in range(2)]
        db.add_all(pupils)
        await db.commit()
        tokens = [issue_teacher_student_invitation_token(tenant.id, s.id) for s in pupils]
    return factory, tokens


@pytest.mark.parametrize("same_request", [True, False], ids=["retry", "competing-orders"])
async def test_concurrent_checkouts_preserve_wallet_and_stock(postgres_sessions, monkeypatch, same_request):
    monkeypatch.setattr(max_notifications, "order_notifications_enabled", lambda: True)
    monkeypatch.setattr(miniapp, "_sync_order_to_sheets", lambda **kwargs: None)
    factory = postgres_sessions
    tenant = "nizhniy-novgorod-partner-a"
    async with factory() as db:
        student = await seed_linked_student(db)
        product, inventory = await seed_product(db, student)
    quantity = 2 if same_request else 3
    payload = MiniAppOrderCreate(
        tenant_slug=tenant, max_user_id=53364725, student_id=student.id,
        items=[MiniAppOrderItemCreate(product_id=product.id, quantity=quantity)],
        request_key="postgres-checkout-retry",
    )
    ready = asyncio.Event()

    async def place(request):
        async with factory() as db:
            await ready.wait()
            return await miniapp.create_miniapp_order(db, payload=request, default_tenant_slug=tenant)

    another = payload if same_request else payload.model_copy(update={"request_key": "postgres-checkout-new"})
    attempts = [asyncio.create_task(place(request)) for request in (payload, another)]
    ready.set()
    results = await asyncio.wait_for(asyncio.gather(*attempts, return_exceptions=True), timeout=15)
    successful = [result for result in results if not isinstance(result, BaseException)]
    if same_request:
        assert len(successful) == 2, results
        assert successful[0].order.id == successful[1].order.id
    else:
        assert len(successful) == 1, results
        error = next(result for result in results if isinstance(result, BaseException))
        assert isinstance(error, miniapp.MiniAppStoreError) and error.status_code == 409
    async with factory() as db:
        order = (await db.scalars(select(Order))).one()
        receipt = await miniapp.get_miniapp_cart(
            db, max_user_id=payload.max_user_id, tenant_slug=tenant,
            student_id=student.id, checkout_key=order.client_request_id,
        )
        assert receipt.checkout_order_number == successful[0].order.order_number
        assert receipt.checkout_public_number == successful[0].order.public_number
        assert len((await db.scalars(select(AstrocoinLedgerEntry))).all()) == 1
        assert len((await db.scalars(select(OrderNotification))).all()) == 1
        balance = await db.scalar(select(Wallet.balance).where(Wallet.student_id == student.id))
        assert balance == 1000 - 120 * quantity
        assert (await db.get(WarehouseInventory, inventory.id)).reserved_quantity == quantity


@pytest.mark.parametrize("scenario", ["one_pupil", "one_account", "repeat"])
async def test_concurrent_bindings_preserve_both_uniqueness_rules(postgres_bindings, scenario):
    factory, tokens = postgres_bindings
    calls = [(41001, tokens[0]), (41002, tokens[0])]
    expected_error = "student_profile_already_bound"
    if scenario == "one_account":
        calls = [(41003, tokens[0]), (41003, tokens[1])]
        expected_error = "student_already_bound"
    elif scenario == "repeat":
        calls = [(41004, tokens[0]), (41004, tokens[0])]
    ready = asyncio.Event()

    async def bind(user_id, token):
        async with factory() as db:
            await ready.wait()
            try:
                _, _, link = await create_invited_student_access_link(db,
                    StudentInvitationLinkCreate(tenant_slug="binding-test", max_user_id=user_id,
                                                token=token))
                return {"link": link.id}
            except AccessServiceError as exc:
                return {"error": exc.code}

    tasks = [asyncio.create_task(bind(*call)) for call in calls]
    ready.set()
    results = await asyncio.wait_for(asyncio.gather(*tasks), timeout=15)
    async with factory() as db:
        links = list(await db.scalars(select(StudentAccessLink).where(
            StudentAccessLink.role == StudentAccessRole.STUDENT,
            StudentAccessLink.status == StudentAccessStatus.ACTIVE,
        )))
    assert len(links) == 1
    if scenario == "repeat":
        assert all(result == {"link": links[0].id} for result in results)
    else:
        assert sum(result == {"link": links[0].id} for result in results) == 1
        assert {"error": expected_error} in results
