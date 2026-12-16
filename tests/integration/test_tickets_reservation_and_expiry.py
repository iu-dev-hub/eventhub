from datetime import datetime, timedelta, timezone

import pytest

from app.core.db import get_db
from app.tickets import services


def _create_event(db, event_id: int, capacity: int, hours_from_now: int = 48):
    start_dt = (datetime.now(timezone.utc) + timedelta(hours=hours_from_now)).isoformat()
    end_dt = (datetime.now(timezone.utc) + timedelta(hours=hours_from_now + 2)).isoformat()
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role, is_student) "
        "VALUES (9901, 'org9901@example.com', 'hash', 'organizer', 0)"
    )
    db.execute(
        "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
        "VALUES (9901, 'Ana Salon', 'Merkez', 500)"
    )
    db.execute(
        "INSERT OR REPLACE INTO events "
        "(id, title, category, venue_id, start_time, end_time, capacity, organizer_id) "
        "VALUES (?, 'Test Etkinligi', 'Konferans', 9901, ?, ?, ?, 9901)",
        (event_id, start_dt, end_dt, capacity),
    )
    db.commit()


def test_user_ticket_limit_max_four_and_capacity_remaining(app):
    with app.app_context():
        db = get_db()
        _create_event(db, event_id=9901, capacity=10)

        for idx in range(1, 9905):
            db.execute(
                "INSERT OR IGNORE INTO users (id, email, password_hash, role, is_student) "
                "VALUES (?, ?, 'hash', 'user', 1)",
                (idx, f"u{idx}@example.com"),
            )
        db.commit()

        for _ in range(4):
            services.purchase_ticket(event_id=9901, user_id=9902)

        assert services.count_user_tickets_for_event(9902, 9901) == 4
        assert services.get_remaining_capacity(9901) == 6

        with pytest.raises(ValueError, match="4"):
            services.purchase_ticket(event_id=9901, user_id=9902)


def test_expired_reservation_cancelled_and_capacity_released(app):
    with app.app_context():
        db = get_db()
        _create_event(db, event_id=9902, capacity=2)
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role, is_student) "
            "VALUES (9903, 'u9903@example.com', 'hash', 'user', 1)"
        )

        old_time = (
            datetime.now(timezone.utc)
            - timedelta(minutes=services.PAYMENT_TIMEOUT_MINUTES + 5)
        ).strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, created_at) "
            "VALUES (9902, 9903, 'reserved', ?)",
            (old_time,),
        )
        db.commit()

        assert services.get_remaining_capacity(9902) == 1

        cancelled_count = services.cancel_expired_reservations()
        assert cancelled_count >= 1
        assert services.get_remaining_capacity(9902) == 2


def test_confirm_and_cancel_ticket_updates_capacity(app):
    with app.app_context():
        db = get_db()
        _create_event(db, event_id=9903, capacity=3)
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role, is_student) "
            "VALUES (9904, 'u9904@example.com', 'hash', 'user', 1)"
        )
        cur = db.execute(
            "INSERT INTO tickets (event_id, user_id, status, created_at) "
            "VALUES (9903, 9904, 'reserved', datetime('now'))"
        )
        db.commit()
        ticket_id = cur.lastrowid

        services.confirm_reservation(ticket_id)
        row = db.execute("SELECT status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        assert row["status"] == "paid"
        assert services.get_remaining_capacity(9903) == 2

        services.cancel_ticket(ticket_id)
        row_after_cancel = db.execute(
            "SELECT status FROM tickets WHERE id = ?", (ticket_id,)
        ).fetchone()
        assert row_after_cancel["status"] == "cancelled"
        assert services.get_remaining_capacity(9903) == 3
