from datetime import date
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Connection,
    Date,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    event,
    select,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, uuid_pk
from app.models.enums import TenantStatus


class City(TimestampMixin, Base):
    __tablename__ = "cities"
    __table_args__ = (
        CheckConstraint(
            "length(order_code) = 3 AND substr(order_code, 1, 1) BETWEEN '0' AND '9' "
            "AND substr(order_code, 2, 1) BETWEEN '0' AND '9' "
            "AND substr(order_code, 3, 1) BETWEEN '0' AND '9'",
            name="order_code_digits",
        ),
    )
    # Assign codes one row at a time even when a flush contains several new cities.
    __mapper_args__ = {"batch": False}

    id: Mapped[UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    order_code: Mapped[str] = mapped_column(String(3), unique=True, nullable=False)

    tenants = relationship("Tenant", back_populates="city")


_CITY_ORDER_CODES = {"НИЖНИЙ НОВГОРОД": "101", "КИРОВ": "102", "БОР": "103"}


def _city_order_code(name: str, used: set[str]) -> str:
    canonical = _CITY_ORDER_CODES.get(" ".join(name.upper().split()))
    if canonical and canonical not in used:
        return canonical
    for code in range(104, 1000):
        if str(code) not in used:
            return str(code)
    raise ValueError("Свободные трёхзначные коды городов для номеров заказов закончились.")


@event.listens_for(City, "before_insert")
def _assign_order_code(mapper, connection: Connection, city: City) -> None:
    if city.order_code:
        return
    if connection.dialect.name == "postgresql":
        # Serialize just city creation, not ordinary checkouts, across workers.
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtext('cities.order_code'))"))
    city.order_code = _city_order_code(city.name, set(connection.scalars(select(City.order_code))))


class Partner(TimestampMixin, Base):
    __tablename__ = "partners"

    id: Mapped[UUID] = uuid_pk()
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)

    tenants = relationship("Tenant", back_populates="partner")


class Tenant(TimestampMixin, Base):
    __tablename__ = "tenants"
    __table_args__ = (
        UniqueConstraint("city_id", "partner_id", name="uq_tenants_city_partner"),
        CheckConstraint(
            "bank_annual_rate_bps >= 0 AND bank_annual_rate_bps <= 10000",
            name="bank_rate_range",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    city_id: Mapped[UUID] = mapped_column(ForeignKey("cities.id"), index=True, nullable=False)
    partner_id: Mapped[UUID] = mapped_column(ForeignKey("partners.id"), index=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[TenantStatus] = mapped_column(default=TenantStatus.ACTIVE, nullable=False)
    departed_access_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    access_freeze_from: Mapped[date | None] = mapped_column(Date)
    access_freeze_until: Mapped[date | None] = mapped_column(Date)
    birthday_reward_amount: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    bank_annual_rate_bps: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    city = relationship("City", back_populates="tenants")
    partner = relationship("Partner", back_populates="tenants")
    venues = relationship("Venue", back_populates="tenant")
    students = relationship("Student", back_populates="tenant")
    staff_assignments = relationship("StaffRoleAssignment", back_populates="tenant")
    warehouses = relationship("Warehouse", back_populates="tenant")
    warehouse_links = relationship(
        "WarehouseTenantLink",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    accrual_rules = relationship(
        "AstrocoinAccrualRule",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    bank_rate_history = relationship(
        "BankRateHistory",
        back_populates="tenant",
        cascade="all, delete-orphan",
    )
    bank_deposits = relationship("BankDeposit", back_populates="tenant")


class AstrocoinAccrualRule(TimestampMixin, Base):
    __tablename__ = "astrocoin_accrual_rules"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "reason",
            name="uq_astrocoin_accrual_rules_tenant_reason",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    tenant_id: Mapped[UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(String(160), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=100, nullable=False)

    tenant = relationship("Tenant", back_populates="accrual_rules")


class Venue(TimestampMixin, Base):
    __tablename__ = "venues"
    __table_args__ = (UniqueConstraint("tenant_id", "slug", name="uq_venues_tenant_slug"),)

    id: Mapped[UUID] = uuid_pk()
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"), index=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    address: Mapped[str | None] = mapped_column(String(260))
    broadcast_keywords: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    broadcast_group_names: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )

    tenant = relationship("Tenant", back_populates="venues")
    students = relationship("Student", back_populates="venue")
    warehouses = relationship("Warehouse", back_populates="venue")
