from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.base  # noqa: F401
from app.bot.max_client import SimulationMaxClient
from app.models.account import MaxAccount, StaffRoleAssignment
from app.models.base import Base
from app.models.enums import (
    AssignmentStatus,
    StaffRole,
    StudentAccessRole,
    StudentAccessStatus,
    StudentStatus,
)
from app.models.student import Student, StudentAccessLink, Wallet
from app.models.tenant import City, Partner, Tenant, Venue
from app.schemas.broadcasts import BroadcastAudienceRequest
from app.services import broadcasts
from app.services.broadcasts import (
    get_broadcast_target_options,
    preview_school_broadcast,
)


@pytest.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def seed_broadcast_audience(db_session):
    city = City(slug="city-a", name="Город")
    partner = Partner(slug="partner-a", name="Партнёр")
    db_session.add_all([city, partner])
    await db_session.flush()
    tenant = Tenant(
        city_id=city.id,
        partner_id=partner.id,
        slug="city-a-partner-a",
        name="Город · Партнёр",
    )
    db_session.add(tenant)
    await db_session.flush()
    configured_venue = Venue(
        tenant_id=tenant.id,
        slug="learning-center",
        name="Учебная площадка",
        broadcast_keywords=["Python"],
        broadcast_group_names=["Scratch общ"],
    )
    db_session.add(configured_venue)

    admin = MaxAccount(max_user_id=1001, display_name="Администратор")
    parent = MaxAccount(max_user_id=1002, display_name="Родитель")
    student_account = MaxAccount(max_user_id=1003, display_name="Ученик")
    db_session.add_all([admin, parent, student_account])
    await db_session.flush()
    db_session.add(
        StaffRoleAssignment(
            tenant_id=tenant.id,
            account_id=admin.id,
            role=StaffRole.ADMIN,
            status=AssignmentStatus.ACTIVE,
        )
    )

    first_student = Student(
        tenant_id=tenant.id,
        student_access_code="student-a",
        first_name="Алиса",
        last_name="Иванова",
        group_name="Python",
        venue_name="Центральная",
        status=StudentStatus.ACTIVE,
    )
    second_student = Student(
        tenant_id=tenant.id,
        student_access_code="student-b",
        first_name="Борис",
        last_name="Петров",
        group_name="Scratch общ",
        venue_name="Сормово",
        status=StudentStatus.ACTIVE,
    )
    db_session.add_all([first_student, second_student])
    await db_session.flush()
    db_session.add_all(
        [
            Wallet(tenant_id=tenant.id, student_id=first_student.id, balance=100),
            Wallet(tenant_id=tenant.id, student_id=second_student.id, balance=900),
            StudentAccessLink(
                tenant_id=tenant.id,
                account_id=parent.id,
                student_id=first_student.id,
                role=StudentAccessRole.PARENT,
                status=StudentAccessStatus.ACTIVE,
            ),
            StudentAccessLink(
                tenant_id=tenant.id,
                account_id=parent.id,
                student_id=second_student.id,
                role=StudentAccessRole.PARENT,
                status=StudentAccessStatus.ACTIVE,
            ),
            StudentAccessLink(
                tenant_id=tenant.id,
                account_id=student_account.id,
                student_id=first_student.id,
                role=StudentAccessRole.STUDENT,
                status=StudentAccessStatus.ACTIVE,
            ),
        ]
    )
    await db_session.commit()
    return admin, tenant


async def test_broadcast_only_links_to_miniapp_and_preserves_image(db_session, monkeypatch):
    admin, tenant = await seed_broadcast_audience(db_session)
    client = SimulationMaxClient()
    monkeypatch.setenv("MAX_BOT_USERNAME", "test_shop_bot")
    monkeypatch.setenv("MAX_MINIAPP_URL", "https://example.test/miniapp")
    monkeypatch.setattr(broadcasts, "get_settings", lambda: Mock(max_bot_token="test_bot_token"))
    monkeypatch.setattr(broadcasts, "MaxApiClient", Mock(return_value=client))
    monkeypatch.setattr(broadcasts, "schedule_staff_notification", AsyncMock())
    report = await broadcasts.send_school_broadcast(
        db_session,
        payload=BroadcastAudienceRequest(
            max_user_id=admin.max_user_id, tenant_slug=tenant.slug, recipient_category="all",
        ),
        title="Новость", message="До встречи!", image_url="https://example.test/news.jpg",
        default_tenant_slug=tenant.slug,
    )
    assert report.delivered_count == len(client.sent_messages) == 2
    for message in client.sent_messages:
        assert message["text"] == "Новость\n\nДо встречи!"
        image, keyboard = message["attachments"]
        assert image == {"type": "image", "payload": {"url": "https://example.test/news.jpg"}}
        [[button]] = keyboard["payload"]["buttons"]
        assert button["type"] == "open_app" and button["web_app"] == "test_shop_bot"


async def test_broadcast_preview_scopes_and_deduplicates_recipients(db_session) -> None:
    admin, tenant = await seed_broadcast_audience(db_session)

    preview = await preview_school_broadcast(
        db_session,
        payload=BroadcastAudienceRequest(
            max_user_id=admin.max_user_id,
            tenant_slug=tenant.slug,
            recipient_category="all",
            group_names=["Python"],
        ),
        default_tenant_slug=tenant.slug,
    )
    assert preview.recipient_count == 2
    assert preview.matched_students == 1

    targeted_preview = await preview_school_broadcast(
        db_session,
        payload=BroadcastAudienceRequest(
            max_user_id=admin.max_user_id,
            tenant_slug=tenant.slug,
            recipient_category="all",
            venue_names=["Центральная"],
        ),
        default_tenant_slug=tenant.slug,
    )
    assert targeted_preview.recipient_count == 2
    assert targeted_preview.matched_students == 1

    combined_preview = await preview_school_broadcast(
        db_session,
        payload=BroadcastAudienceRequest(
            max_user_id=admin.max_user_id,
            tenant_slug=tenant.slug,
            recipient_category="all",
            venue_names=["Учебная площадка"],
            lesson_modes=["offline"],
        ),
        default_tenant_slug=tenant.slug,
    )
    assert combined_preview.recipient_count == 2
    assert combined_preview.matched_students == 1
    assert combined_preview.selected_lesson_modes == ["offline"]

    options = await get_broadcast_target_options(
        db_session,
        max_user_id=admin.max_user_id,
        tenant_slug=tenant.slug,
    )
    configured_option = next(
        item for item in options.venues if item.name == "Учебная площадка"
    )
    assert options.can_manage_venues is True
    assert configured_option.matched_group_count == 2

    low_balance_parents = await preview_school_broadcast(
        db_session,
        payload=BroadcastAudienceRequest(
            max_user_id=admin.max_user_id,
            tenant_slug=tenant.slug,
            recipient_category="parents",
            audience_filter="low_balance",
            balance_threshold=300,
        ),
        default_tenant_slug=tenant.slug,
    )
    assert low_balance_parents.recipient_count == 1
    assert low_balance_parents.matched_students == 1
