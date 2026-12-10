
"""BR-2.7: Events bilet ve rezervasyon bağımlılığı testleri."""

import pytest

from app.core.db import get_db
from app.events.services import get_event_booking_summary

pytestmark = pytest.mark.unit


@pytest.fixture
def booking_db(app):
    with app.app_context():
        db = get_db()

        db.execute(
            "INSERT INTO users "
            "(id, email, password_hash, role, organizer_approved) "
            "VALUES (1, 'events-booking@example.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Test Salonu', 'Ankara', 100)"
        )
        db.execute(
            "INSERT INTO events "
            "(id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (1, 'Test Etkinliği', 'Eğitim', 1, "
            "'2027-01-15T10:00', '2027-01-15T12:00', "
            "100, 50, 'published', 1)"
        )
        db.commit()

        yield db


def test_event_without_bookings(booking_db):
    summary = get_event_booking_summary(booking_db, 1)

    assert summary is not None
    assert summary["paid_tickets"] == 0
    assert summary["reserved_tickets"] == 0
    assert summary["confirmed_reservations"] == 0
    assert summary["pending_reservations"] == 0
    assert summary["has_active_bookings"] is False


@pytest.mark.parametrize(
    "status,expected_active",
    [
        ("paid", True),
        ("reserved", True),
        ("cancelled", False),
    ],
)
def test_ticket_statuses(booking_db, status, expected_active):
    booking_db.execute(
        "INSERT INTO tickets "
        "(event_id, user_id, status, created_at) "
        "VALUES (?, ?, ?, ?)",
        (1, 1, status, "2026-12-08T12:00:00"),
    )
    booking_db.commit()

    summary = get_event_booking_summary(booking_db, 1)

    assert summary["has_active_bookings"] is expected_active
    assert summary["paid_tickets"] == int(status == "paid")
    assert summary["reserved_tickets"] == int(status == "reserved")


@pytest.mark.parametrize(
    "status,expected_active",
    [
        ("confirmed", True),
        ("pending", True),
        ("cancelled", False),
    ],
)
def test_reservation_statuses(booking_db, status, expected_active):
    payment_id = booking_db.execute(
        "INSERT INTO payments "
        "(amount, card_last4, success, message, seats, created_at) "
        "VALUES (50, '1234', 1, 'Test', '[]', ?)",
        ("2026-12-08T12:00:00",),
    ).lastrowid

    booking_db.execute(
        "INSERT INTO reservations "
        "(payment_id, event_id, user_id, status, created_at) "
        "VALUES (?, 1, 1, ?, ?)",
        (payment_id, status, "2026-12-08T12:00:00"),
    )
    booking_db.commit()

    summary = get_event_booking_summary(booking_db, 1)

    assert summary["has_active_bookings"] is expected_active
    assert summary["confirmed_reservations"] == int(status == "confirmed")
    assert summary["pending_reservations"] == int(status == "pending")


@pytest.mark.parametrize("event_id", [None, 0, -1, True, "abc", 99999])
def test_invalid_or_unknown_event(booking_db, event_id):
    assert get_event_booking_summary(booking_db, event_id) is None


def test_cancelled_bookings_not_counted(booking_db):
    booking_db.execute(
        "INSERT INTO tickets "
        "(event_id, user_id, status, created_at) "
        "VALUES (1, 1, 'cancelled', ?)",
        ("2026-12-08T12:00:00",),
    )
    booking_db.commit()

    summary = get_event_booking_summary(booking_db, 1)

    assert summary["has_active_bookings"] is False
