"""#335: BR-4.1 (%20 erken kayıt), BR-4.2 (%25 öğrenci) ve dinamik fiyat testleri."""

from datetime import datetime, timedelta, timezone

from app.core.db import get_db
from app.payments import services


class _RecordingGateway:
    """Kendisine gönderilen tutarı kaydeden test gateway'i."""

    def __init__(self):
        self.charged_amounts = []

    def charge(self, card_number, amount, currency="TRY"):
        self.charged_amounts.append(amount)
        return {
            "success": True,
            "error_code": None,
            "message": "Ödeme başarılı",
            "transaction_id": "TXN-335-TEST",
            "amount": amount,
            "currency": currency,
        }


def _seed_event_user_seats(app, days_until_event, unit_price, seats, is_student=False):
    now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
    start_time = (now + timedelta(days=days_until_event)).isoformat(timespec="seconds")
    end_time = (now + timedelta(days=days_until_event, hours=2)).isoformat(timespec="seconds")

    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (951, 'org335@test.com', 'hash', 'organizer', 1)"
        )
        user_id = db.execute(
            "INSERT INTO users (email, password_hash, role, is_student) "
            "VALUES (?, 'hash', 'participant', ?)",
            (f"u335_{days_until_event}_{int(is_student)}_{unit_price}@test.com", int(is_student)),
        ).lastrowid
        db.execute(
            "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
            "VALUES (951, 'Salon 335', 'Kampüs', 100)"
        )
        event_id = db.execute(
            "INSERT INTO events (title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES (?, ?, ?, ?, ?, ?, ?, 'published', 951)",
            ("Konser 335", "Müzik", 951, start_time, end_time, 100, unit_price),
        ).lastrowid
        for code in seats:
            db.execute(
                "INSERT INTO seats (event_id, seat_code, status) VALUES (?, ?, 'locked')",
                (event_id, code),
            )
        db.commit()
    return now, event_id, user_id


def test_dynamic_price_no_discount_replaces_hardcoded_100(app, monkeypatch):
    gateway = _RecordingGateway()
    monkeypatch.setattr(services, "get_payment_gateway", lambda: gateway)

    now, event_id, user_id = _seed_event_user_seats(
        app, days_until_event=5, unit_price=250.0, seats=["A1", "A2"], is_student=False
    )
    with app.app_context():
        result = services.process_payment(
            "4111111111114242", 999, ["A1", "A2"], event_id=event_id, user_id=user_id, now=now
        )
        assert result["success"] is True
        assert gateway.charged_amounts == [500.0]
        row = get_db().execute("SELECT amount FROM payments ORDER BY id DESC LIMIT 1").fetchone()
        assert row["amount"] == 500.0


def test_early_bird_discount_boundary_13_vs_14_days(app):
    now, ev_14, u_14 = _seed_event_user_seats(
        app, days_until_event=14, unit_price=200.0, seats=["B1"], is_student=False
    )
    _, ev_13, u_13 = _seed_event_user_seats(
        app, days_until_event=13, unit_price=200.0, seats=["B2"], is_student=False
    )
    with app.app_context():
        db = get_db()
        p14 = services.calculate_dynamic_price(db, ev_14, 1, user_id=u_14, now=now)
        p13 = services.calculate_dynamic_price(db, ev_13, 1, user_id=u_13, now=now)
        assert p14["early_bird_applied"] is True
        assert p14["early_bird_discount"] == 40.0
        assert p14["total_amount"] == 160.0
        assert p13["early_bird_applied"] is False
        assert p13["total_amount"] == 200.0


def test_student_discount_applied_for_verified_student(app, monkeypatch):
    gateway = _RecordingGateway()
    monkeypatch.setattr(services, "get_payment_gateway", lambda: gateway)

    now, event_id, user_id = _seed_event_user_seats(
        app, days_until_event=5, unit_price=200.0, seats=["C1", "C2"], is_student=True
    )
    with app.app_context():
        result = services.process_payment(
            "4111111111114242", 0, ["C1", "C2"], event_id=event_id, user_id=user_id, now=now
        )
        assert result["success"] is True
        assert gateway.charged_amounts == [300.0]


def test_early_bird_and_student_discounts_combined(app, monkeypatch):
    gateway = _RecordingGateway()
    monkeypatch.setattr(services, "get_payment_gateway", lambda: gateway)

    now, event_id, user_id = _seed_event_user_seats(
        app, days_until_event=20, unit_price=200.0, seats=["D1", "D2"], is_student=True
    )
    with app.app_context():
        db = get_db()
        pricing = services.calculate_dynamic_price(db, event_id, 2, user_id=user_id, now=now)
        assert pricing["subtotal"] == 400.0
        assert pricing["early_bird_discount"] == 80.0
        assert pricing["student_discount"] == 100.0
        assert pricing["total_amount"] == 220.0

        result = services.process_payment(
            "4111111111114242", 0, ["D1", "D2"], event_id=event_id, user_id=user_id, now=now
        )
        assert result["success"] is True
        assert gateway.charged_amounts == [220.0]
