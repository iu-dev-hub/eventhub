"""#332: Koltuksuz rezervasyon tabanli odeme akisi ve sunucu tarafli tutar dogrulama testleri."""

from datetime import datetime, timedelta, timezone

from app.core.db import get_db
from app.payments import services


class _RecordingGateway:
    def __init__(self):
        self.charged_amounts = []

    def charge(self, card_number, amount, currency="TRY"):
        self.charged_amounts.append(amount)
        return {
            "success": True,
            "error_code": None,
            "message": "Ödeme başarılı",
            "transaction_id": "TXN-332-TEST",
            "amount": amount,
            "currency": currency,
        }


def _seed_reservation(app, price=275.0, seats_json="[]", status="pending"):
    now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
    start_time = (now + timedelta(days=5)).isoformat(timespec="seconds")
    end_time = (now + timedelta(days=5, hours=2)).isoformat(timespec="seconds")
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (932, 'org332@test.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
            "VALUES (933, 'user332@test.com', 'hash', 'participant')"
        )
        db.execute(
            "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
            "VALUES (932, 'Salon 332', 'Kampüs', 100)"
        )
        event_id = db.execute(
            "INSERT INTO events (title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES ('Seminer 332', 'Teknoloji', 932, ?, ?, 100, ?, 'published', 932)",
            (start_time, end_time, price),
        ).lastrowid
        payment_id = db.execute(
            "INSERT INTO payments (amount, card_last4, success, message, seats, created_at) "
            "VALUES (0, NULL, 0, 'Beklemede', ?, ?)",
            (seats_json, now.isoformat(timespec="seconds")),
        ).lastrowid
        reservation_id = db.execute(
            "INSERT INTO reservations "
            "(payment_id, event_id, user_id, ticket_code, status, created_at) "
            "VALUES (?, ?, 933, ?, ?, ?)",
            (payment_id, event_id, f"R{payment_id:05d}", status, now.isoformat(timespec="seconds")),
        ).lastrowid
        db.commit()
    return event_id, reservation_id


def test_payments_page_with_valid_reservation_hides_no_seats_warning(app, client):
    event_id, reservation_id = _seed_reservation(app, price=275.0)
    resp = client.get(f"/payments/?reservation_id={reservation_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Seminer 332" in html
    assert f"#{reservation_id}" in html
    assert "275 TL" in html
    assert f'id="no-seats-warning" class="alert alert-warning d-none"' in html
    assert 'id="payment-content" class="row g-3 g-md-4 "' in html


def test_payments_page_with_invalid_reservation_redirects_safely(app, client):
    resp = client.get("/payments/?reservation_id=999999&event_id=7", follow_redirects=False)
    assert resp.status_code in (301, 302)
    assert "tickets" in resp.headers["Location"]


def test_pay_api_ignores_tampered_client_amount_for_reservation(app, client, monkeypatch):
    gateway = _RecordingGateway()
    monkeypatch.setattr(services, "get_payment_gateway", lambda: gateway)

    _, reservation_id = _seed_reservation(app, price=275.0)
    resp = client.post(
        "/api/payment/pay",
        json={
            "cardNumber": "4111111111114242",
            "amount": 1,  # Istemciden gelen sahte tutar
            "reservationId": reservation_id,
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["success"] is True
    assert data["amount"] == 275.0
    assert gateway.charged_amounts == [275.0]
