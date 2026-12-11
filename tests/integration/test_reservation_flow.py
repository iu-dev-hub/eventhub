"""TG-317: 15 dakikalık rezervasyon akışı entegrasyon testi."""

from datetime import datetime, timedelta, timezone

from app.tickets import services


def test_reservation_holds_capacity_for_15_minutes(app):
    """Rezervasyon kontenjanı geçici olarak düşürür, süre dolunca geri açar."""
    with app.app_context():
        db = services.get_db()
        future = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")

        db.execute(
            "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Salon', 'Addr', 100)"
        )
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash) "
            "VALUES (1, 'u@test.com', 'x')"
        )
        db.execute(
            """
            INSERT INTO events (id, title, category, venue_id, start_time, end_time,
                                capacity, price, status, organizer_id)
            VALUES (10, 'Test Event', 'Test', 1, ?, ?, 5, 0, 'published', 1)
            """,
            (future, future),
        )
        db.commit()

        before = services.get_remaining_capacity(10)
        assert before == 5

        services.reserve_ticket(10, 1)
        after_reserve = services.get_remaining_capacity(10)
        assert after_reserve == 4

        old_time = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        db.execute(
            "UPDATE tickets SET created_at = ? WHERE event_id = 10 AND status = 'reserved'",
            (old_time,),
        )
        db.commit()

        cancelled = services.cancel_expired_reservations()
        assert cancelled == 1

        after_cancel = services.get_remaining_capacity(10)
        assert after_cancel == 5
