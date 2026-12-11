from datetime import datetime, timedelta, timezone

import pytest

from app.core.db import get_db
from app.tickets import services


def _future_iso(minutes: int = 180) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M")


def _seed_event(
    db,
    *,
    event_id: int,
    capacity: int,
    minutes_from_now: int = 180,
    title: str = "Bilet Test Etkinligi",
) -> None:
    db.execute(
        "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
        "VALUES (901, 'Ana Salon', 'Kampus', 500)"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (901, 'org901@example.com', 'hash', 'organizer')"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (902, 'u902@example.com', 'hash', 'user')"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (903, 'u903@example.com', 'hash', 'user')"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (904, 'u904@example.com', 'hash', 'user')"
    )
    db.execute(
        "INSERT OR IGNORE INTO events "
        "(id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) "
        "VALUES (?, ?, 'Konferans', 901, ?, ?, ?, 100.0, 'published', 901)",
        (
            event_id,
            title,
            _future_iso(minutes_from_now),
            _future_iso(minutes_from_now + 120),
            capacity,
        ),
    )
    db.commit()


def test_purchase_cancel_and_reopen_capacity_flow(app):
    with app.app_context():
        db = get_db()
        _seed_event(db, event_id=701, capacity=2, minutes_from_now=180)

        t1 = services.purchase_ticket(event_id=701, user_id=902)
        assert services.get_remaining_capacity(701) == 1

        t2 = services.purchase_ticket(event_id=701, user_id=903)
        assert services.get_remaining_capacity(701) == 0

        with pytest.raises(ValueError):
            services.purchase_ticket(event_id=701, user_id=904)

        services.cancel_ticket(t1)
        assert services.get_remaining_capacity(701) == 1

        with pytest.raises(ValueError):
            services.cancel_ticket(t1)

        t3 = services.purchase_ticket(event_id=701, user_id=904)
        assert t3 > 0
        assert services.get_remaining_capacity(701) == 0
        assert t2 > 0


def test_reservation_confirm_and_expiry_release_capacity(app):
    with app.app_context():
        db = get_db()
        _seed_event(db, event_id=702, capacity=2, minutes_from_now=180)

        res_id = services.reserve_ticket(event_id=702, user_id=902)
        assert services.get_remaining_capacity(702) == 1

        services.confirm_reservation(res_id)
        status_row = db.execute("SELECT status FROM tickets WHERE id = ?", (res_id,)).fetchone()
        assert status_row["status"] == "paid"
        assert services.get_remaining_capacity(702) == 1

        expired_iso = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, created_at) "
            "VALUES (702, 903, 'reserved', ?)",
            (expired_iso,),
        )
        db.commit()

        removed = services.cancel_expired_reservations()
        assert removed == 1
        assert services.get_remaining_capacity(702) == 1


def test_waitlist_when_full_and_capacity_after_cancellation(app):
    with app.app_context():
        db = get_db()
        _seed_event(db, event_id=703, capacity=1, minutes_from_now=180)
        db.execute(
            "CREATE TABLE IF NOT EXISTS waitlist ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "user_id INTEGER NOT NULL, "
            "event_id INTEGER NOT NULL, "
            "created_at TEXT NOT NULL)"
        )
        db.commit()

        with pytest.raises(ValueError):
            services.join_waitlist(user_id=902, event_id=703)

        ticket_id = services.purchase_ticket(event_id=703, user_id=902)
        assert services.get_remaining_capacity(703) == 0

        services.join_waitlist(user_id=903, event_id=703)
        assert services.is_user_on_waitlist(user_id=903, event_id=703) is True

        with pytest.raises(ValueError):
            services.join_waitlist(user_id=903, event_id=703)

        services.cancel_ticket(ticket_id)
        assert services.get_remaining_capacity(703) == 1
        assert services.is_user_on_waitlist(user_id=903, event_id=703) is True


def test_sales_cutoff_boundary_and_qr_validation_states(app):
    with app.app_context():
        db = get_db()
        _seed_event(db, event_id=704, capacity=2, minutes_from_now=45)

        with pytest.raises(ValueError):
            services.validate_sales_open(704)

        with pytest.raises(ValueError):
            services.purchase_ticket(event_id=704, user_id=902)

        with pytest.raises(ValueError):
            services.reserve_ticket(event_id=704, user_id=902)

        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
            "VALUES (704, 902, 'paid', 'QR-SCENARIO-01', datetime('now'))"
        )
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
            "VALUES (704, 903, 'reserved', 'QR-SCENARIO-UNPAID', datetime('now'))"
        )
        db.commit()

        with pytest.raises(ValueError):
            services.validate_and_use_ticket("QR-SCENARIO-YOK")

        with pytest.raises(ValueError):
            services.validate_and_use_ticket("QR-SCENARIO-UNPAID")

        used_info = services.validate_and_use_ticket("QR-SCENARIO-01")
        assert used_info["status"] == "used"
        assert used_info["event_id"] == 704
        assert used_info["user_id"] == 902

        with pytest.raises(ValueError):
            services.validate_and_use_ticket("QR-SCENARIO-01")


