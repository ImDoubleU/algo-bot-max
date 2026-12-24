import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.enums import StudentAccessRole, StudentAccessStatus
from app.models.student import Contact, ContactStudentLink, StudentAccessLink
from app.schemas.access import AccessLinkCreate
from app.schemas.miniapp import MiniAppStudentUpdate
from app.services.access import create_contact_access_links
from app.services.miniapp import MiniAppStoreError, update_miniapp_student
from tests.test_miniapp_student_bulk import registry as _registry

registry = _registry


async def edit(db, student, previous, new, actor=1):
    return await update_miniapp_student(
        db, student_id=student.id, default_tenant_slug="nn",
        payload=MiniAppStudentUpdate(
            max_user_id=actor, first_name=student.first_name, last_name="Иванов",
            lms_student_id=student.lms_student_id, venue_name=student.venue_name,
            group_name=student.group_name, course_name=student.course_name,
            status=student.status, teacher_name=student.teacher_name,
            parent_contact_changes=[{"previous_id": previous, "contact_id": new}],
        ),
    )


async def contact(db, number, name, *children):
    school = children[0].tenant_id
    owner = Contact(tenant_id=school, external_contact_id=number, display_name=name)
    db.add(owner)
    await db.flush()
    for student in children:
        db.add(ContactStudentLink(
            tenant_id=school, student_id=student.id, contact_id=owner.id
        ))
    await db.commit()
    return owner


async def test_edit_moves_one_child_and_preserves_siblings_and_other_contacts(registry):
    db, first, second = registry
    shared = await contact(db, "010", "Мама", first, second)
    await contact(db, "020", "Папа", second)
    result = await edit(db, second, "010", " 0030 ")
    records = {row.student_id: row for row in result.students}
    assert records[first.id].parent_contact_ids == ["010"]
    assert records[first.id].parent_max_user_ids == [4]
    assert set(records[second.id].parent_contact_ids) == {"0030", "020"}
    assert set(records[second.id].parent_names) == {"Мама", "Папа"}
    assert not records[second.id].parent_max_user_ids
    assert (shared.external_contact_id, shared.display_name) == ("010", "Мама")
    audit = await db.scalar(select(AuditLog).where(AuditLog.action == "student.updated"))
    assert audit.payload["before"]["parent_contact_ids"] == ["010", "020"]
    assert audit.payload["after"]["parent_contact_ids"] == ["0030", "020"]
    links = await create_contact_access_links(db, AccessLinkCreate(
        tenant_slug="nn", contact_id="0030", max_user_id=987, role=StudentAccessRole.PARENT,
    ))
    assert [link.student_id for link in links] == [second.id]
    with pytest.raises(MiniAppStoreError, match="уже подключён") as error:
        await edit(db, second, "0030", "040")
    assert error.value.status_code == 409


async def test_edit_first_id_or_reuse_contact_without_overwriting_its_name(registry):
    db, first, second = registry
    await contact(db, "007", "Елена", first)
    await edit(db, second, None, "001")
    with pytest.raises(MiniAppStoreError, match="Контакты изменились"):
        await edit(db, second, None, "002")
    result = await edit(db, second, "001", "007")
    assert all(row.parent_contact_ids == ["007"] for row in result.students)
    assert all(row.parent_names == ["Елена"] for row in result.students)


async def test_edit_rejected_when_parent_connected_or_without_permission(registry):
    db, first, second = registry
    await contact(db, "001", "Елена", first)
    with pytest.raises(MiniAppStoreError, match="уже подключён"):
        await edit(db, first, "001", "002")
    for actor in (2, 3):
        with pytest.raises(MiniAppStoreError) as error:
            await edit(db, second, None, "003", actor)
        assert error.value.status_code == 403
    link = await db.scalar(select(StudentAccessLink))
    link.status = StudentAccessStatus.REVOKED
    await db.commit()
    result = await edit(db, first, "001", "002", actor=2)
    assert result.students[0].parent_contact_ids == ["002"]


async def test_stale_duplicate_and_invalid_ids_are_not_applied(registry):
    db, _, second = registry
    await contact(db, "001", "Иван", second)
    await contact(db, "002", "Анна", second)
    for old, new in (("004", "005"), ("001", "002"), ("002", " "), ("001", "2,3")):
        with pytest.raises(MiniAppStoreError):
            await edit(db, second, old, new)
    assert not (await db.scalars(select(AuditLog))).all()
    assert set((await db.scalars(select(Contact.external_contact_id))).all()) == {"001", "002"}
