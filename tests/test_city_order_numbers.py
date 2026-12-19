import sqlite3
from uuid import uuid4

import pytest
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.db.base  # noqa: F401
from alembic import command
from app.core.config import get_settings
from app.models.base import Base
from app.models.store import Order, format_order_number
from app.models.student import Student
from app.models.tenant import City, Partner, Tenant, _city_order_code


def test_public_number_expands_without_truncating_the_ordinal():
    assert format_order_number("101", 18) == "1010018"
    assert format_order_number("102", 9999) == "1029999"
    assert format_order_number("103", 10000) == "10310000"


def test_order_codes_never_overflow_the_three_digit_range():
    used = {str(code) for code in range(104, 999)}
    assert _city_order_code("Новый город", used) == "999"
    with pytest.raises(ValueError, match="коды городов"):
        _city_order_code("Другой город", used | {"999"})


def test_city_codes_survive_rename_and_disambiguate_in_one_flush():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        cities = [
            City(slug="boris", name="Борисоглебск"),
            City(slug="bor", name="Бор"),
            City(slug="spb", name="Санкт-Петербург"),
            City(slug="sp", name="Сергиев Посад"),
        ]
        db.add_all(cities)
        db.commit()
        assert [city.order_code for city in cities] == ["104", "103", "105", "106"]
        cities[2].name = "Петербург"
        db.commit()
        assert cities[2].order_code == "105"


def test_orm_defaults_and_unique_number_across_partners_in_same_city():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        city = City(slug="nn", name="Нижний Новгород")
        for index in ("one", "two"):
            school = Tenant(
                slug=index, name=index, city=city, partner=Partner(slug=index, name=index),
            )
            child = Student(tenant=school, student_access_code=index, first_name=index)
            db.add(child)
            db.flush()
            order = Order(
                tenant_id=school.id, student_id=child.id, order_number=18, total_astrocoins=100,
            )
            db.add(order)
            if index == "one":
                db.commit()
                assert order.public_number == "1010018"
                city.name = "Новое название"
                db.commit()
                assert order.public_number == "1010018"
            else:
                with pytest.raises(IntegrityError, match="orders.city_code, orders.order_number"):
                    db.flush()


@pytest.fixture
def old_orders_db(tmp_path, monkeypatch):
    path = tmp_path / "order-codes.db"
    monkeypatch.setenv("DATABASE_SYNC_URL", f"sqlite:///{path.as_posix()}")
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{path.as_posix()}")
    get_settings.cache_clear()
    config = Config("alembic.ini")
    config.attributes["configure_logger"] = False
    try:
        command.upgrade(config, "20261212_0048")
        yield config, path
    finally:
        get_settings.cache_clear()


def _insert_legacy_order(db, city_id, number):
    partner, tenant, student, order = (uuid4().hex for _ in range(4))
    db.execute("INSERT INTO partners (id, slug, name) VALUES (?, ?, ?)", (partner,) * 3)
    db.execute(
        "INSERT INTO tenants (id, city_id, partner_id, slug, name, status) "
        "VALUES (?, ?, ?, ?, ?, 'ACTIVE')", (tenant, city_id, partner, tenant, tenant),
    )
    db.execute(
        "INSERT INTO students (id, tenant_id, student_access_code, first_name, status) "
        "VALUES (?, ?, ?, ?, 'ACTIVE')", (student, tenant, student, student),
    )
    db.execute(
        "INSERT INTO orders (id, tenant_id, student_id, order_number, status, total_astrocoins) "
        "VALUES (?, ?, ?, ?, 'ISSUED_TO_STUDENT', 100)", (order, tenant, student, number),
    )


def test_upgrade_and_downgrade_preserve_historical_numbers(old_orders_db):
    config, path = old_orders_db
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        for name in ("Нижний Новгород", "Бор", "Киров"):
            city_id = uuid4().hex
            db.execute(
                "INSERT INTO cities (id, slug, name) VALUES (?, ?, ?)", (city_id, name, name),
            )
            _insert_legacy_order(db, city_id, 18)
        _insert_legacy_order(db, city_id, 27)
        before = db.execute("SELECT id, order_number FROM orders ORDER BY id").fetchall()
    command.upgrade(config, "20261219_0049")
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert set(db.execute("SELECT city_code, order_number FROM orders")) == {
            ("101", 18), ("103", 18), ("102", 18), ("102", 27),
        }
        for invalid_code in ("АВС", "12", "1000", "1a1"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute("UPDATE cities SET order_code=? WHERE order_code='102'", (invalid_code,))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE orders SET order_number=18 WHERE order_number=27")
    command.downgrade(config, "20261212_0048")
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT id, order_number FROM orders ORDER BY id").fetchall() == before
        assert "city_code" not in {row[1] for row in db.execute("PRAGMA table_info(orders)")}
        assert "order_code" not in {row[1] for row in db.execute("PRAGMA table_info(cities)")}


def test_upgrade_rejects_conflicting_history_before_schema_change(old_orders_db):
    config, path = old_orders_db
    with sqlite3.connect(path) as db:
        city_id = uuid4().hex
        db.execute("INSERT INTO cities (id, slug, name) VALUES (?, 'bor', 'Бор')", (city_id,))
        _insert_legacy_order(db, city_id, 18)
        _insert_legacy_order(db, city_id, 18)
    with pytest.raises(RuntimeError, match="duplicate order number 18"):
        command.upgrade(config, "20261219_0049")
    with sqlite3.connect(path) as db:
        assert "order_code" not in {row[1] for row in db.execute("PRAGMA table_info(cities)")}
        assert db.execute("SELECT order_number FROM orders").fetchall() == [(18,), (18,)]
