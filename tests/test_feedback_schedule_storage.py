import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.base  # noqa: F401
from app.api.routes import miniapp
from app.models.account import MaxAccount, StaffRoleAssignment
from app.models.base import Base
from app.models.enums import StaffRole
from app.models.student import Student
from app.models.tenant import City, Partner, Tenant
from app.schemas.feedback_schedule import FeedbackScheduleSave


@pytest.fixture
async def storage(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        tenant = Tenant(
            slug="feedback-school",
            name="School",
            city=City(slug="feedback-city", name="City"),
            partner=Partner(slug="feedback-partner", name="Partner"),
        )
        a = MaxAccount(max_user_id=1001, display_name="Иванов Иван")
        b = MaxAccount(max_user_id=1002, display_name="Петров Петр")
        db.add_all([tenant, a, b])
        await db.flush()
        for account in [a, b]:
            db.add(
                StaffRoleAssignment(
                    tenant_id=tenant.id, account_id=account.id, role=StaffRole.TEACHER
                )
            )
            db.add(
                Student(
                    tenant_id=tenant.id,
                    student_access_code=str(account.max_user_id),
                    first_name="Student",
                    group_name="Общая группа сб 10:00",
                    teacher_name=account.display_name,
                )
            )
        await db.commit()

        async def allowed(*args, **kwargs):
            return True

        monkeypatch.setattr(miniapp, "is_global_superadmin", allowed)
        yield db, tenant, a, b, factory
    await engine.dispose()


def identity(account, tenant):
    return SimpleNamespace(max_user_id=account.max_user_id, tenant_slug=tenant.slug)


def payload(revision=0):
    return FeedbackScheduleSave.model_validate(
        {
            "group_name": "Общая группа сб 10:00",
            "revision": revision,
            "schedule": {
                "course": "Питон Старт 1-й год",
                "mode": "group",
                "rows": [
                    {
                        "id": str(uuid4()),
                        "date": "2026-10-04",
                        "lesson": 1,
                        "number": 1,
                        "repeat": False,
                        "skipped": False,
                    }
                ],
            },
        }
    )


@pytest.mark.asyncio
async def test_schedule_survives_new_session_and_is_private_to_account(storage):
    db, tenant, a, b, factory = storage
    saved = await miniapp.miniapp_save_feedback_schedule(
        payload(), db, identity(a, tenant), tenant.slug
    )
    assert saved["revision"] == 1
    async with factory() as fresh:
        loaded = await miniapp.miniapp_feedback_schedules(fresh, identity(a, tenant), tenant.slug)
        assert json.loads(loaded.body)["schedules"]["Общая группа сб 10:00"] == saved
        other = await miniapp.miniapp_feedback_schedules(fresh, identity(b, tenant), tenant.slug)
        assert json.loads(other.body)["schedules"] == {}
    assert loaded.headers["cache-control"] == "private, no-store"


@pytest.mark.asyncio
async def test_stale_revision_and_migration_do_not_overwrite_server_schedule(storage):
    db, tenant, a, _, _ = storage
    who = identity(a, tenant)
    slug = tenant.slug
    original = payload()
    await miniapp.miniapp_save_feedback_schedule(original, db, who, slug)
    with pytest.raises(HTTPException) as conflict:
        await miniapp.miniapp_save_feedback_schedule(payload(), db, who, slug)
    assert conflict.value.status_code == 409
    changed = payload(1)
    await miniapp.miniapp_save_feedback_schedule(changed, db, who, slug)
    with pytest.raises(HTTPException) as conflict:
        await miniapp.miniapp_save_feedback_schedule(payload(1), db, who, slug)
    assert conflict.value.status_code == 409
    result = await miniapp.miniapp_feedback_schedules(db, who, slug)
    data = json.loads(result.body)["schedules"][original.group_name]
    assert data["revision"] == 2
    assert data["schedule"] == changed.schedule.model_dump(mode="json")


@pytest.mark.asyncio
async def test_foreign_group_and_tenant_are_denied(storage):
    db, tenant, a, _, _ = storage
    forbidden = payload()
    forbidden.group_name = "Чужая группа"
    with pytest.raises(HTTPException) as denied:
        await miniapp.miniapp_save_feedback_schedule(
            forbidden, db, identity(a, tenant), tenant.slug
        )
    assert denied.value.status_code == 403
    with pytest.raises(HTTPException) as denied:
        await miniapp.miniapp_feedback_schedules(db, identity(a, tenant), "another-school")
    assert denied.value.status_code == 403


@pytest.mark.asyncio
async def test_teacher_cannot_create_custom_group_in_school_without_teacher_role(
    storage, monkeypatch,
):
    db, tenant, teacher, _, _ = storage
    other_school = Tenant(slug="foreign-city", name="Other school",
                          city=City(slug="foreign-city", name="Other city"),
                          partner_id=tenant.partner_id)
    db.add(other_school)
    await db.commit()
    monkeypatch.setattr(miniapp, "is_global_superadmin", lambda *a, **k: _not_superadmin())
    monkeypatch.setattr(miniapp, "feedback_teacher_is_enabled", lambda *a, **k: True)
    raw = payload().model_dump(mode="json")
    raw["group_name"] = "Своя группа"
    raw["schedule"]["custom_group"] = True
    with pytest.raises(HTTPException) as denied:
        await miniapp.miniapp_save_feedback_schedule(
            FeedbackScheduleSave.model_validate(raw), db, identity(teacher, other_school),
            other_school.slug,
        )
    assert denied.value.status_code == 403


@pytest.mark.asyncio
async def test_out_of_course_material_rejected_and_repeat_normalized(storage):
    db, tenant, a, _, _ = storage
    bad = payload()
    bad.schedule.rows[0].lesson = 99
    with pytest.raises(HTTPException) as denied:
        await miniapp.miniapp_save_feedback_schedule(bad, db, identity(a, tenant), tenant.slug)
    assert denied.value.status_code == 422
    good = payload()
    duplicate = good.schedule.rows[0].model_copy(update={"id": uuid4(), "number": 2})
    good.schedule.rows.append(duplicate)
    result = await miniapp.miniapp_save_feedback_schedule(
        good, db, identity(a, tenant), tenant.slug
    )
    assert result["schedule"]["rows"][1]["repeat"] is True


@pytest.mark.parametrize(
    "field,value",
    [
        ("date", "2026-02-31"),
        ("date", 1800000000),
        ("lesson", True),
        ("lesson", 1.5),
        ("number", 0),
        ("skipped", "false"),
    ],
)
def test_schedule_rejects_malformed_rows(field, value):
    raw = payload().model_dump(mode="json")
    raw["schedule"]["rows"][0][field] = value
    with pytest.raises(ValidationError):
        FeedbackScheduleSave.model_validate(raw)


@pytest.mark.asyncio
async def test_enabled_teacher_can_save_own_schedule_but_not_foreign_group(storage, monkeypatch):
    db, tenant, teacher, other, _ = storage
    monkeypatch.setattr(miniapp, "is_global_superadmin", lambda *a, **k: _not_superadmin())
    monkeypatch.setattr(
        miniapp,
        "feedback_teacher_is_enabled",
        lambda user_id, roles: user_id == teacher.max_user_id and StaffRole.TEACHER in roles,
    )
    saved = await miniapp.miniapp_save_feedback_schedule(
        payload(), db, identity(teacher, tenant), tenant.slug
    )
    assert saved["revision"] == 1
    forbidden = payload(1)
    forbidden.group_name = "Чужая группа"
    with pytest.raises(HTTPException) as denied:
        await miniapp.miniapp_save_feedback_schedule(
            forbidden, db, identity(teacher, tenant), tenant.slug
        )
    assert denied.value.status_code == 403
    with pytest.raises(HTTPException) as denied:
        await miniapp.miniapp_feedback_catalog(db, identity(other, tenant))
    assert denied.value.status_code == 403


async def _not_superadmin():
    return False


@pytest.mark.asyncio
async def test_custom_groups_are_private_and_do_not_create_astrocoin_students(storage):
    db, tenant, teacher, other, factory = storage
    before = await db.scalar(select(func.count()).select_from(Student))
    raw = payload().model_dump(mode="json")
    raw["group_name"] = "Индивидуально: Маша"
    raw["schedule"].update(custom_group=True, mode="individual", members=["Маша Иванова"],
                           cadence={"kind": "weekdays", "weekdays": [1, 3]})
    saved = await miniapp.miniapp_save_feedback_schedule(
        FeedbackScheduleSave.model_validate(raw), db, identity(teacher, tenant), tenant.slug
    )
    assert saved["schedule"]["custom_group"] is True
    assert saved["schedule"]["members"] == ["Маша Иванова"]
    assert await db.scalar(select(func.count()).select_from(Student)) == before
    async with factory() as fresh:
        own = await miniapp.miniapp_feedback_schedules(
            fresh, identity(teacher, tenant), tenant.slug
        )
        assert json.loads(own.body)["schedules"][raw["group_name"]] == saved
        foreign = await miniapp.miniapp_feedback_schedules(
            fresh, identity(other, tenant), tenant.slug
        )
        assert raw["group_name"] not in json.loads(foreign.body)["schedules"]


@pytest.mark.asyncio
async def test_imported_group_cannot_be_converted_to_custom_or_disable_astrocoins(storage):
    db, tenant, teacher, _, _ = storage
    raw = payload().model_dump(mode="json")
    raw["schedule"].update(custom_group=True, mode="online", members=["Постороннее имя"])
    result = await miniapp.miniapp_save_feedback_schedule(
        FeedbackScheduleSave.model_validate(raw), db, identity(teacher, tenant), tenant.slug
    )
    assert result["schedule"]["custom_group"] is False
    assert result["schedule"]["mode"] == "group"
    assert result["schedule"]["members"] == []


@pytest.mark.asyncio
async def test_custom_group_flag_does_not_grant_access_to_foreign_imported_group(storage):
    db, tenant, teacher, other, _ = storage
    db.add(Student(tenant_id=tenant.id, student_access_code="foreign-custom-guard",
                   first_name="Student", group_name="Чужая импортированная группа",
                   teacher_name=other.display_name))
    await db.commit()
    raw = payload().model_dump(mode="json")
    raw["group_name"] = "Чужая импортированная группа"
    raw["schedule"]["custom_group"] = True
    with pytest.raises(HTTPException) as denied:
        await miniapp.miniapp_save_feedback_schedule(
            FeedbackScheduleSave.model_validate(raw), db, identity(teacher, tenant), tenant.slug
        )
    assert denied.value.status_code == 403


@pytest.mark.parametrize("change", ["backwards_date", "number_gap", "empty_weekdays"])
def test_new_schedule_rules_reject_invalid_order_and_cadence(change):
    raw = payload().model_dump(mode="json")
    first = raw["schedule"]["rows"][0]
    second = {**first, "id": str(uuid4()), "date": "2026-10-11", "lesson": 2, "number": 2}
    raw["schedule"]["rows"].append(second)
    if change == "backwards_date":
        second["date"] = "2026-10-01"
    elif change == "number_gap":
        second["number"] = 3
    else:
        raw["schedule"]["cadence"] = {"kind": "weekdays", "weekdays": []}
    with pytest.raises(ValidationError):
        FeedbackScheduleSave.model_validate(raw)


def test_schedule_accepts_two_lessons_on_one_day():
    raw = payload().model_dump(mode="json")
    first = raw["schedule"]["rows"][0]
    raw["schedule"]["rows"].append({**first, "id": str(uuid4()), "lesson": 2, "number": 2})
    result = FeedbackScheduleSave.model_validate(raw)
    assert result.schedule.rows[0].date == result.schedule.rows[1].date


@pytest.mark.asyncio
async def test_custom_lessons_survive_server_save_without_becoming_repeats(storage):
    db, tenant, teacher, _, factory = storage
    data = payload()
    raw = data.model_dump(mode="json")
    raw["schedule"]["rows"] += [
        {
            "id": str(uuid4()),
            "date": "2026-10-11",
            "number": 2,
            "lesson": None,
            "topic": "Встреча с разработчиком",
            "repeat": False,
            "skipped": False,
        },
        {
            "id": str(uuid4()),
            "date": "2026-10-18",
            "number": 3,
            "lesson": None,
            "topic": "Экскурсия",
            "repeat": False,
            "skipped": False,
        },
    ]
    result = await miniapp.miniapp_save_feedback_schedule(
        FeedbackScheduleSave.model_validate(raw), db, identity(teacher, tenant), tenant.slug
    )
    assert [r["repeat"] for r in result["schedule"]["rows"]] == [False, False, False]
    async with factory() as fresh:
        response = await miniapp.miniapp_feedback_schedules(
            fresh, identity(teacher, tenant), tenant.slug
        )
        rows = json.loads(response.body)["schedules"][data.group_name]["schedule"]["rows"]
        assert rows[-1]["topic"] == "Экскурсия" and rows[-1]["lesson"] is None


@pytest.mark.parametrize(
    "lesson,topic,repeat",
    [
        (None, "Тема", True),
        (1, "Тема", False),
        (None, "а" * 201, False),
    ],
)
def test_invalid_custom_material_is_rejected(lesson, topic, repeat):
    raw = payload().model_dump(mode="json")
    raw["schedule"]["rows"][0].update(lesson=lesson, topic=topic, repeat=repeat)
    with pytest.raises(ValidationError):
        FeedbackScheduleSave.model_validate(raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("topic", [None, "", "   "])
async def test_lesson_without_topic_survives_server_save(storage, topic):
    db, tenant, teacher, _, factory = storage
    raw = payload().model_dump(mode="json")
    raw["schedule"]["rows"][0].update(lesson=None, topic=topic, repeat=False)
    saved = await miniapp.miniapp_save_feedback_schedule(
        FeedbackScheduleSave.model_validate(raw), db, identity(teacher, tenant), tenant.slug
    )
    assert saved["schedule"]["rows"][0]["topic"] == ""
    async with factory() as fresh:
        loaded = await miniapp.miniapp_feedback_schedules(
            fresh, identity(teacher, tenant), tenant.slug
        )
        row = json.loads(loaded.body)["schedules"][raw["group_name"]]["schedule"]["rows"][0]
        assert row["lesson"] is None and row["topic"] == "" and row["repeat"] is False
