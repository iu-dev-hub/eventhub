"""#334: BR-4.4, BR-4.5, mükerrer iade engeli ve güvenli tekrar deneme testleri."""

from datetime import datetime, timedelta, timezone

from app.core.db import get_db
from app.payments import refunds


class _FlakyGateway:
    def __init__(self, fail_times=0, error_code="TEMPORARY_ERROR", retryable=True):
        self.fail_times = fail_times
        self.error_code = error_code
        self.retryable = retryable
        self.calls = 0

    def refund(self, transaction_id, amount, currency="TRY", idempotency_key=None):
        self.calls += 1
        if self.calls <= self.fail_times:
            return {
                "success": False,
                "retryable": self.retryable,
                "error_code": self.error_code,
                "message": "Geçici ağ hatası",
                "refund_id": None,
            }
        return {
            "success": True,
            "retryable": False,
            "error_code": None,
            "message": "İade başarılı",
            "refund_id": f"RFD-TEST-{self.calls}",
        }


def _seed(app, hours_until_event=200, amount=300.0, status="published"):
    now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
    start_time = (now + timedelta(hours=hours_until_event)).isoformat(timespec="seconds")
    end_time = (now + timedelta(hours=hours_until_event + 2)).isoformat(timespec="seconds")
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (901, 'org334@test.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
            "VALUES (902, 'user334@test.com', 'hash', 'participant')"
        )
        db.execute(
            "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
            "VALUES (901, 'Salon 334', 'Kampüs', 100)"
        )
        event_id = db.execute(
            "INSERT INTO events (title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("Konser 334", "Müzik", 901, start_time, end_time, 100, amount, status, 901),
        ).lastrowid
        payment_id = db.execute(
            "INSERT INTO payments (amount, card_last4, success, message, seats, created_at) "
            "VALUES (?, '4242', 1, 'Ödeme başarılı', '[\"A1\"]', ?)",
            (amount, now.isoformat(timespec="seconds")),
        ).lastrowid
        reservation_id = db.execute(
            "INSERT INTO reservations "
            "(payment_id, event_id, user_id, ticket_code, status, created_at) "
            "VALUES (?, ?, 902, ?, 'confirmed', ?)",
            (payment_id, event_id, f"T{payment_id:05d}", now.isoformat(timespec="seconds")),
        ).lastrowid
        db.execute(
            "INSERT INTO seats (event_id, seat_code, status) VALUES (?, 'A1', 'sold')",
            (event_id,),
        )
        db.execute(
            "INSERT INTO reservation_seats (reservation_id, event_id, seat_code, created_at) "
            "VALUES (?, ?, 'A1', ?)",
            (reservation_id, event_id, now.isoformat(timespec="seconds")),
        )
        db.commit()
    return now, event_id, reservation_id


def test_calculate_refund_rate_boundaries():
    now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
    assert refunds.calculate_refund_rate(now + timedelta(hours=168), now) == 1.0
    assert refunds.calculate_refund_rate(now + timedelta(days=10), now) == 1.0
    assert refunds.calculate_refund_rate(now + timedelta(hours=167, minutes=59), now) == 0.5
    assert refunds.calculate_refund_rate(now + timedelta(hours=48), now) == 0.5
    assert refunds.calculate_refund_rate(now + timedelta(hours=47, minutes=59), now) == 0.0
    assert refunds.calculate_refund_rate(now - timedelta(hours=1), now) == 0.0


def test_participant_cancellation_full_half_and_zero_refund(app):
    now, _, res_full = _seed(app, hours_until_event=200, amount=400.0)
    _, _, res_half = _seed(app, hours_until_event=72, amount=400.0)
    _, _, res_zero = _seed(app, hours_until_event=24, amount=400.0)
    with app.app_context():
        assert refunds.refund_reservation(res_full, now=now)["refundAmount"] == 400.0
        assert refunds.refund_reservation(res_half, now=now)["refundAmount"] == 200.0
        out_zero = refunds.refund_reservation(res_zero, now=now)
        assert out_zero["refundAmount"] == 0.0
        assert out_zero["status"] == "no_refund"


def test_organizer_event_cancellation_refunds_all_paid_100_percent(app):
    now, event_id, reservation_id = _seed(
        app, hours_until_event=10, amount=250.0, status="cancelled"
    )
    with app.app_context():
        db = get_db()
        ticket_id = db.execute(
            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
            "VALUES (?, 902, 'paid', 'QR-334-1', ?)",
            (event_id, now.isoformat(timespec="seconds")),
        ).lastrowid
        db.commit()
        summary = refunds.process_event_cancellation_refunds(event_id, now=now)
        assert summary["processed"] == 2
        assert summary["refundedCount"] == 2
        assert summary["failedCount"] == 0
        assert summary["totalRefunded"] == 500.0
        res = db.execute(
            "SELECT status FROM reservations WHERE id = ?", (reservation_id,)
        ).fetchone()
        tkt = db.execute("SELECT status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        assert res["status"] == "cancelled"
        assert tkt["status"] == "cancelled"


def test_idempotency_prevents_duplicate_refund(app, monkeypatch):
    gateway = _FlakyGateway(fail_times=0)
    monkeypatch.setattr(refunds, "get_payment_gateway", lambda: gateway)
    now, _, reservation_id = _seed(app, hours_until_event=200, amount=150.0)
    with app.app_context():
        first = refunds.refund_reservation(reservation_id, now=now, idempotency_key="idem-334-1")
        second = refunds.refund_reservation(reservation_id, now=now, idempotency_key="idem-334-1")
        assert first["success"] is True and first["idempotent"] is False
        assert second["success"] is True and second["idempotent"] is True
        assert gateway.calls == 1


def test_retry_recovers_from_transient_error(app, monkeypatch):
    gateway = _FlakyGateway(fail_times=2)
    monkeypatch.setattr(refunds, "get_payment_gateway", lambda: gateway)
    now, _, reservation_id = _seed(app, hours_until_event=200, amount=180.0)
    with app.app_context():
        result = refunds.refund_reservation(
            reservation_id, now=now, max_retries=3, backoff_seconds=0.0
        )
        assert result["success"] is True and result["attempts"] == 3 and gateway.calls == 3


def test_permanent_error_does_not_retry(app, monkeypatch):
    gateway = _FlakyGateway(fail_times=5, error_code="INVALID_TRANSACTION", retryable=False)
    monkeypatch.setattr(refunds, "get_payment_gateway", lambda: gateway)
    now, _, reservation_id = _seed(app, hours_until_event=200, amount=180.0)
    with app.app_context():
        result = refunds.refund_reservation(
            reservation_id, now=now, max_retries=3, backoff_seconds=0.0
        )
        assert result["success"] is False
        assert result["status"] == "failed"
        assert result["attempts"] == 1
        row = (
            get_db()
            .execute("SELECT status FROM reservations WHERE id = ?", (reservation_id,))
            .fetchone()
        )
        assert row["status"] == "confirmed"
