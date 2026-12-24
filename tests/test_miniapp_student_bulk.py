from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.base  # noqa: F401
from app.models.account import MaxAccount, StaffRoleAssignment, StaffVenueScope
from app.models.audit import AuditLog
from app.models.base import Base
from app.models.enums import StaffRole, StudentAccessRole, StudentAccessStatus, StudentStatus
from app.models.student import Student, StudentAccessLink, StudentHistoryEvent, Wallet
from app.models.tenant import City, Partner, Tenant, Venue
from app.schemas.miniapp import MiniAppStudentBulkChanges, MiniAppStudentBulkUpdate
from app.services.miniapp import (
    MiniAppStoreError,
    list_miniapp_student_registry,
    update_miniapp_students_bulk,
)


@pytest.fixture
async def registry():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        school = Tenant(slug="nn", name="Нижний Новгород",
                        partner=Partner(slug="algo", name="Algo"),
                        city=City(slug="nn", name="Нижний Новгород"))
        admin, director, teacher, parent = [MaxAccount(max_user_id=i) for i in range(1, 5)]
        db.add_all([school, admin, director, teacher, parent])
        await db.flush()
        hall = Venue(tenant_id=school.id, slug="hall", name="Холл")
        studio = Venue(tenant_id=school.id, slug="studio", name="Студия")
        director_role = StaffRoleAssignment(tenant_id=school.id, account_id=director.id,
                                            role=StaffRole.PARTNER_DIRECTOR)
        db.add_all([
            hall, studio, director_role,
            StaffRoleAssignment(tenant_id=school.id, account_id=admin.id, role=StaffRole.ADMIN),
            StaffRoleAssignment(tenant_id=school.id, account_id=teacher.id, role=StaffRole.TEACHER),
        ])
        await db.flush()
        db.add(StaffVenueScope(assignment_id=director_role.id, venue_id=hall.id))
        first = Student(tenant_id=school.id, student_access_code="one", lms_student_id="LMS-1",
                        first_name="Алиса", teacher_name="Старый преподаватель",
                        group_name="Группа 1",
                        venue_id=hall.id, venue_name=hall.name, course_name="Python")
        second = Student(tenant_id=school.id, student_access_code="two", first_name="Иван",
                         teacher_name="Старый преподаватель", group_name="Группа 2",
                         venue_id=studio.id, venue_name=studio.name, course_name="Геймдизайн")
        db.add_all([first, second])
        await db.flush()
        db.add(StudentAccessLink(tenant_id=school.id, student_id=first.id, account_id=parent.id,
                                 role=StudentAccessRole.PARENT))
        db.add(Wallet(tenant_id=school.id, student_id=first.id, balance=980))
        await db.commit()
        yield db, first, second
    await engine.dispose()


async def update(db, max_user_id, ids, **changes):
    return await update_miniapp_students_bulk(
        db, default_tenant_slug="nn",
        payload=MiniAppStudentBulkUpdate(
            max_user_id=max_user_id, student_ids=ids,
            changes=MiniAppStudentBulkChanges(**changes),
        ),
    )


async def test_bulk_changes_and_audit_keep_identifiers_links_and_balances(registry):
    db, first, second = registry
    before_link = await db.scalar(select(StudentAccessLink))
    result = await update(db, 1, [first.id, second.id, first.id],
                          teacher_name="Новый преподаватель",
                          course_name="Основы программирования")
    assert (result.updated, result.unchanged) == (2, 0)
    assert first.teacher_name == second.teacher_name == "Новый преподаватель"
    assert first.course_name == second.course_name == "Основы программирования"
    assert [first.group_name, second.group_name] == ["Группа 1", "Группа 2"]
    assert [first.venue_name, second.venue_name] == ["Холл", "Студия"]
    assert first.lms_student_id == "LMS-1"
    assert first.status == second.status == StudentStatus.ACTIVE
    assert before_link.status == StudentAccessStatus.ACTIVE
    assert (await db.scalar(select(StudentAccessLink.id))) == before_link.id
    assert await db.scalar(select(Wallet.balance)) == 980
    events = (await db.scalars(select(StudentHistoryEvent))).all()
    logs = (await db.scalars(select(AuditLog))).all()
    assert len(events) == len(logs) == 2
    assert {event.student_id for event in events} == {first.id, second.id}
    assert all(event.changed_fields == ["teacher_name", "course_name"] for event in events)
    assert len({log.payload["bulk_edit_id"] for log in logs}) == 1
    assert all(log.payload["before"]["teacher_name"] == "Старый преподаватель" for log in logs)
    assert all(log.payload["after"]["teacher_name"] == "Новый преподаватель" for log in logs)

    retry = await update(db, 1, [first.id, second.id], teacher_name="Новый преподаватель")
    assert (retry.updated, retry.unchanged) == (0, 2)
    assert len((await db.scalars(select(AuditLog))).all()) == 2


async def test_scoped_venue_dropdown_uses_current_name_and_original_id(registry):
    db, first, _ = registry
    hall = await db.get(Venue, first.venue_id)
    hall.name = "Новый зал"
    await db.commit()
    options = await list_miniapp_student_registry(db, max_user_id=2, tenant_slug="nn")
    assert options.venue_scope_restricted
    assert options.venue_names == ["Новый зал"]
    assert options.students[0].venue_name == "Новый зал"
    await update(db, 2, [first.id], venue_name="Новый зал")
    assert first.venue_id == hall.id
    assert first.venue_name == "Новый зал"
    assert len((await db.scalars(select(Venue))).all()) == 2
    teacher = await list_miniapp_student_registry(db, max_user_id=3, tenant_slug="nn")
    assert not teacher.venue_names and not teacher.course_names


async def test_bulk_rejects_entire_selection_outside_permissions(registry):
    db, first, second = registry
    for who, ids, changes, status in (
        (3, [first.id], {"teacher_name": "Другой"}, 403),
        (2, [first.id, second.id], {"teacher_name": "Другой"}, 403),
        (2, [first.id], {"venue_name": "Студия"}, 403),
        (1, [first.id, uuid4()], {"teacher_name": "Другой"}, 404),
        (1, [first.id], {}, 422),
    ):
        with pytest.raises(MiniAppStoreError) as error:
            await update(db, who, ids, **changes)
        assert error.value.status_code == status
    assert first.teacher_name == second.teacher_name == "Старый преподаватель"
    assert first.venue_name == "Холл"
    assert (await db.scalars(select(AuditLog))).all() == []

    allowed = await update(db, 2, [first.id], group_name="Новая группа")
    assert (allowed.updated, allowed.unchanged) == (1, 0)
    assert first.group_name == "Новая группа"
    assert second.group_name == "Группа 2"
