"""BR-2.7: Etkinlik güvenli silme servisi birim testleri."""

import sqlite3
from pathlib import Path

import pytest

from app.events import services

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "app" / "core" / "schema.sql"


@pytest.fixture
def deletion_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.executemany(
        "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
        "VALUES (?, ?, 'hash', ?, ?)",
        [
            (1, "owner@example.com", "organizer", 1),
            (2, "other@example.com", "organizer", 1),
            (3, "pending@example.com", "organizer", 0),
            (4, "participant@example.com", "participant", 0),
            (5, "admin@example.com", "admin", 0),
        ],
    )
    conn.execute(
        "INSERT INTO venues (id, name, address, capacity) "
        "VALUES (1, 'Ana Salon', 'Beyazıt, İstanbul', 150)"
    )
    conn.executemany(
        "INSERT INTO events "
        "(id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) "
        "VALUES (?, ?, ?, 1, '2027-06-10T10:00', '2027-06-10T12:00', 80, 100.0, ?, 1)",
        [
            (10, "Biletsiz Taslak", "Eğitim", "draft"),
            (11, "Biletsiz Yayında", "Konser", "published"),
            (12, "İptal Edilmiş Etkinlik", "Konser", "cancelled"),
        ],
    )
    conn.commit()
    try:
        yield conn
    finally:
        conn.close()


def test_delete_unlinked_draft_event_succeeds_and_keeps_other_records(deletion_db):
    ok, errors = services.delete_event(deletion_db, 10, 1)
    assert ok is True
    assert errors == []
    assert services.get_event(deletion_db, 10) is None
    # Salon ve diğer etkinlikler korunur
    assert services.get_venue(deletion_db, 1) is not None
    assert services.get_event(deletion_db, 11) is not None


def test_delete_unlinked_published_event_succeeds(deletion_db):
    ok, errors = services.delete_event(deletion_db, 11, 1)
    assert ok is True
    assert errors == []
    assert services.get_event(deletion_db, 11) is None


@pytest.mark.parametrize("ticket_status", ["paid", "reserved", "cancelled"])
def test_delete_event_with_ticket_record_is_blocked(deletion_db, ticket_status):
    deletion_db.execute(
        "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
        "VALUES (100, 11, 4, ?, '2026-12-17T10:00:00')",
        (ticket_status,),
    )
    deletion_db.commit()

    assert services.can_safely_delete_event(deletion_db, 11) is False
    ok, errors = services.delete_event(deletion_db, 11, 1)
    assert ok is False
    assert "bilet" in errors[0].lower()
    assert services.get_event(deletion_db, 11) is not None
    assert deletion_db.execute("SELECT COUNT(*) FROM tickets WHERE id = 100").fetchone()[0] == 1


@pytest.mark.parametrize("res_status", ["confirmed", "pending", "cancelled"])
def test_delete_event_with_reservation_and_payment_is_blocked(deletion_db, res_status):
    deletion_db.execute(
        "INSERT INTO payments (id, amount, card_last4, success, message, seats, created_at) "
        "VALUES (200, 100.0, '4242', 1, 'OK', '[\"A1\"]', '2026-12-17T10:00:00')"
    )
    deletion_db.execute(
        "INSERT INTO reservations (id, payment_id, event_id, user_id, status, created_at) "
        "VALUES (300, 200, 11, 4, ?, '2026-12-17T10:00:00')",
        (res_status,),
    )
    deletion_db.commit()

    assert services.can_safely_delete_event(deletion_db, 11) is False
    ok, errors = services.delete_event(deletion_db, 11, 1)
    assert ok is False
    assert "rezervasyon" in errors[0].lower()
    assert services.get_event(deletion_db, 11) is not None
    assert deletion_db.execute("SELECT COUNT(*) FROM payments WHERE id = 200").fetchone()[0] == 1
    assert (
        deletion_db.execute("SELECT COUNT(*) FROM reservations WHERE id = 300").fetchone()[0] == 1
    )


@pytest.mark.parametrize("seat_status", ["locked", "sold"])
def test_delete_event_with_locked_or_sold_seat_is_blocked(deletion_db, seat_status):
    deletion_db.execute(
        "INSERT INTO seats (event_id, seat_code, status) VALUES (11, 'A1', ?)",
        (seat_status,),
    )
    deletion_db.commit()

    ok, errors = services.delete_event(deletion_db, 11, 1)
    assert ok is False
    assert "koltuk" in errors[0].lower()
    assert services.get_event(deletion_db, 11) is not None


def test_delete_cancelled_event_is_blocked_to_preserve_history(deletion_db):
    ok, errors = services.delete_event(deletion_db, 12, 1)
    assert ok is False
    assert "İptal edilmiş" in errors[0]
    assert services.get_event(deletion_db, 12)["status"] == "cancelled"


@pytest.mark.parametrize("unauthorized_user_id", [2, 3, 4, 5])
def test_unauthorized_users_cannot_delete_event(deletion_db, unauthorized_user_id):
    with pytest.raises(services.EventPermissionError):
        services.delete_event(deletion_db, 10, unauthorized_user_id)
    assert services.get_event(deletion_db, 10) is not None


@pytest.mark.parametrize("bad_id", [0, -5, True, "10", None])
def test_delete_event_rejects_invalid_ids(deletion_db, bad_id):
    ok, errors = services.delete_event(deletion_db, bad_id, 1)
    assert ok is False
    assert errors == ["Geçersiz etkinlik kimliği."]
    assert services.get_event_deletion_blocker(deletion_db, bad_id) == "Geçersiz etkinlik kimliği."


def test_delete_nonexistent_event_returns_not_found(deletion_db):
    ok, errors = services.delete_event(deletion_db, 99999, 1)
    assert ok is False
    assert errors == ["Etkinlik bulunamadı."]


def test_delete_event_rolls_back_and_preserves_data_on_db_error(deletion_db):
    deletion_db.execute(
        "CREATE TRIGGER prevent_event_delete BEFORE DELETE ON events "
        "BEGIN SELECT RAISE(ABORT, 'forced db failure'); END"
    )
    deletion_db.commit()

    ok, errors = services.delete_event(deletion_db, 10, 1)
    assert ok is False
    assert errors
    assert services.get_event(deletion_db, 10) is not None
