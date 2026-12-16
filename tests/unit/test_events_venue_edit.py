"""Salon düzenleme (update_venue) servis birim testleri (BR-2.1, BR-2.3)."""

import pytest

from app.core.db import get_db
from app.events import services


@pytest.fixture
def venue_db(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (1, 'org_v@example.com', 'x', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) VALUES "
            "(1, 'Salon A', 'Beyazıt, İstanbul', 100), "
            "(2, 'Salon B', 'Kadıköy, İstanbul', 200)"
        )
        db.commit()
        yield db


def test_update_venue_valid_updates_fields_and_preserves_id(venue_db):
    ok, venue, errors = services.update_venue(
        venue_db, 1, "  Salon A Yenilendi  ", "  Fatih, İstanbul  ", 150
    )

    assert ok is True
    assert errors == []
    assert venue == {
        "id": 1,
        "name": "Salon A Yenilendi",
        "address": "Fatih, İstanbul",
        "capacity": 150,
    }


def test_update_venue_same_name_allowed_for_self(venue_db):
    ok, venue, errors = services.update_venue(venue_db, 1, "Salon A", "Yeni Adres", 120)

    assert ok is True
    assert errors == []
    assert venue["name"] == "Salon A"
    assert venue["address"] == "Yeni Adres"
    assert venue["capacity"] == 120


def test_update_venue_duplicate_other_venue_name_rejected(venue_db):
    ok, venue, errors = services.update_venue(venue_db, 1, "Salon B", "Adres", 120)

    assert ok is False
    assert venue is None
    assert errors == ["Bu isimde bir salon zaten mevcut."]
    assert services.get_venue(venue_db, 1)["name"] == "Salon A"


@pytest.mark.parametrize(
    ("name", "address", "capacity"),
    [
        ("", "Adres", 50),
        ("   ", "Adres", 50),
        ("Salon A", "", 50),
        ("Salon A", "   ", 50),
        ("Salon A", "Adres", ""),
        ("Salon A", "Adres", None),
    ],
)
def test_update_venue_missing_fields_rejected(venue_db, name, address, capacity):
    ok, venue, errors = services.update_venue(venue_db, 1, name, address, capacity)

    assert ok is False
    assert venue is None
    assert "zorunludur" in errors[0]
    assert services.get_venue(venue_db, 1)["capacity"] == 100


def test_update_venue_name_over_100_chars_rejected(venue_db):
    ok_100, venue_100, err_100 = services.update_venue(venue_db, 1, "X" * 100, "Adres", 100)
    assert ok_100 is True
    assert err_100 == []
    assert len(venue_100["name"]) == 100

    ok, venue, errors = services.update_venue(venue_db, 1, "X" * 101, "Adres", 100)

    assert ok is False
    assert venue is None
    assert "en fazla 100 karakter" in errors[0]
    assert len(services.get_venue(venue_db, 1)["name"]) == 100


@pytest.mark.parametrize("valid_cap", [1, 100, 10000])
def test_update_venue_valid_capacity_boundaries(venue_db, valid_cap):
    ok, venue, errors = services.update_venue(venue_db, 1, "Salon A", "Adres", valid_cap)

    assert ok is True
    assert errors == []
    assert venue["capacity"] == valid_cap


@pytest.mark.parametrize("bad_cap", [-1, 0, -5, "abc", "12.5", True])
def test_update_venue_invalid_capacity_rejected(venue_db, bad_cap):
    ok, venue, errors = services.update_venue(venue_db, 1, "Salon A", "Adres", bad_cap)

    assert ok is False
    assert venue is None
    assert errors
    assert services.get_venue(venue_db, 1)["capacity"] == 100


def test_update_venue_rejects_capacity_below_linked_event_capacity(venue_db):
    venue_db.execute(
        "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) VALUES "
        "(10, 'Büyük Konferans', 'Eğitim', 1, '2027-01-10T10:00', '2027-01-10T12:00', "
        "100, 50, 'published', 1)"
    )
    venue_db.commit()

    # 99 < 100 -> reddedilmeli (BVA alt sınır)
    ok_low, venue_low, errors_low = services.update_venue(venue_db, 1, "Salon A", "Adres", 99)
    assert ok_low is False
    assert venue_low is None
    assert "100" in errors_low[0]
    assert services.get_venue(venue_db, 1)["capacity"] == 100

    # 100 == 100 -> kabul edilmeli (BVA tam sınır)
    ok_eq, venue_eq, errors_eq = services.update_venue(venue_db, 1, "Salon A Güncel", "Adres", 100)
    assert ok_eq is True
    assert errors_eq == []
    assert venue_eq["capacity"] == 100

    # 101 > 100 -> kabul edilmeli (BVA üst sınır) ve venue_id korunmalı
    ok_hi, venue_hi, errors_hi = services.update_venue(venue_db, 1, "Salon A Güncel", "Adres", 101)
    assert ok_hi is True
    assert errors_hi == []
    assert venue_hi["capacity"] == 101
    linked = venue_db.execute("SELECT venue_id, capacity FROM events WHERE id = 10").fetchone()
    assert linked["venue_id"] == 1
    assert linked["capacity"] == 100


@pytest.mark.parametrize("bad_id", [0, -1, True, 999])
def test_update_venue_invalid_or_missing_id(venue_db, bad_id):
    ok, venue, errors = services.update_venue(venue_db, bad_id, "Salon X", "Adres", 50)

    assert ok is False
    assert venue is None
    assert errors


def test_delete_venue_unlinked_succeeds(venue_db):
    ok, errors = services.delete_venue(venue_db, 2)

    assert ok is True
    assert errors == []
    assert services.get_venue(venue_db, 2) is None
    assert services.get_venue(venue_db, 1) is not None


def test_delete_venue_with_linked_event_is_blocked(venue_db):
    venue_db.execute(
        "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) VALUES "
        "(11, 'Bağlı Seminer', 'Eğitim', 1, '2027-01-10T10:00', '2027-01-10T12:00', "
        "50, 0, 'draft', 1)"
    )
    venue_db.commit()

    ok, errors = services.delete_venue(venue_db, 1)

    assert ok is False
    assert "bağlı etkinlikler" in errors[0]
    assert services.get_venue(venue_db, 1) is not None


@pytest.mark.parametrize("bad_id", [0, -1, True, 999])
def test_delete_venue_invalid_or_missing_id(venue_db, bad_id):
    ok, errors = services.delete_venue(venue_db, bad_id)

    assert ok is False
    assert errors
