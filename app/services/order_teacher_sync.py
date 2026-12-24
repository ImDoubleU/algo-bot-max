"""Keep order teacher assignments aligned with the current student record."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.store import Order
from app.models.student import Student


def normalize_public_order_number(value: str) -> str:
    """Return a public order number in digits-only form."""
    return re.sub(r"\D", "", str(value or ""))


async def sync_orders_for_student_teacher(
    db: AsyncSession,
    *,
    student: Student,
) -> int:
    """Update existing orders after a student's teacher assignment changes."""
    teacher_name = " ".join((student.teacher_name or "").split())
    if not teacher_name:
        return 0
    result = await db.execute(
        update(Order)
        .where(
            Order.tenant_id == student.tenant_id,
            Order.student_id == student.id,
            or_(Order.teacher_name.is_(None), Order.teacher_name != teacher_name),
        )
        .values(teacher_name=teacher_name)
        .execution_options(synchronize_session="fetch")
    )
    return int(result.rowcount or 0)


@dataclass
class OrderTeacherSyncResult:
    requested: list[str] = field(default_factory=list)
    found: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    skipped_without_teacher: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


async def sync_order_teachers(
    db: AsyncSession,
    *,
    public_numbers: list[str] | None = None,
    commit: bool = True,
) -> OrderTeacherSyncResult:
    """Repair order snapshots from their linked students.

    When ``public_numbers`` is omitted, every order is checked. Public numbers
    are matched against the city-prefixed number shown in the mini app.
    """
    requested = [normalize_public_order_number(value) for value in (public_numbers or [])]
    requested = list(dict.fromkeys(value for value in requested if value))
    rows = list(
        (
            await db.execute(
                select(Order, Student).join(Student, Student.id == Order.student_id)
            )
        ).all()
    )
    if requested:
        by_public_number = {
            normalize_public_order_number(order.public_number): (order, student)
            for order, student in rows
        }
        selected = [by_public_number[number] for number in requested if number in by_public_number]
    else:
        selected = rows

    result = OrderTeacherSyncResult(requested=requested)
    selected_numbers = {
        normalize_public_order_number(order.public_number) for order, _student in selected
    }
    result.found = [number for number in requested if number in selected_numbers]
    result.missing = [number for number in requested if number not in selected_numbers]

    for order, student in selected:
        public_number = normalize_public_order_number(order.public_number)
        teacher_name = " ".join((student.teacher_name or "").split())
        if not teacher_name:
            result.skipped_without_teacher.append(public_number)
        elif order.teacher_name == teacher_name:
            result.unchanged.append(public_number)
        else:
            order.teacher_name = teacher_name
            result.changed.append(public_number)

    if commit:
        await db.commit()
    return result


__all__ = [
    "OrderTeacherSyncResult",
    "normalize_public_order_number",
    "sync_order_teachers",
    "sync_orders_for_student_teacher",
]
