"""Ödeme API entegrasyonu ve oturum/hata yönetimi testleri (TG-199, TG-261..TG-266)."""

import pytest

from app import create_app
from app.core.db import get_db, init_db
from app.payments import services
from tests.payment_test_utils import login_test_client, seed_payment_data


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "LOG_FILE", tmp_path / "payment_logs.json")
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test_api_int.db")})
    with app.app_context():
        init_db()
        seed_payment_data()
        db = get_db()
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
            "VALUES (42, 'user42@example.com', 'test-hash', 'participant')"
        )
        for ev_id in (3, 12):
            db.execute(
                "INSERT OR IGNORE INTO events "
                "(id, title, category, venue_id, start_time, end_time, "
                "capacity, price, status, organizer_id) "
                "VALUES (?, 'Test Event', 'Test', 1, "
                "'2027-01-01 10:00:00', '2027-01-01 12:00:00', "
                "100, 150, 'published', 7)",
                (ev_id,),
            )
        db.commit()
    return login_test_client(app.test_client())


def test_lock_and_unlock_respect_event_id(client):
    """TG-262: /api/seats/lock ve /api/seats/unlock eventId parametresini dikkate alır."""
    lock_resp = client.post("/api/seats/lock", json={"seats": ["D1"], "eventId": 12})
    assert lock_resp.status_code == 200
    lock_data = lock_resp.get_json()
    assert lock_data["success"] is True
    assert lock_data["eventId"] == 12

    status_resp = client.get("/api/seats/status?event_id=12&seats=D1")
    assert status_resp.status_code == 200
    assert status_resp.get_json()["seats"][0]["status"] == "locked"

    unlock_resp = client.post("/api/seats/unlock", json={"seats": ["D1"], "eventId": 12})
    assert unlock_resp.status_code == 200
    assert unlock_resp.get_json()["released"] == ["D1"]


def test_pay_uses_logged_in_session_user_id_and_idempotency(client):
    """TG-261, TG-263, TG-264: Oturumdaki user_id ve idempotencyKey ödeme kaydına işlenir."""
    with client.session_transaction() as sess:
        sess["user_id"] = 42

    client.post("/api/seats/lock", json={"seats": ["E1"], "eventId": 3})

    payload = {
        "cardNumber": "4242424242424242",
        "amount": 150,
        "seats": ["E1"],
        "eventId": 3,
        "idempotencyKey": "pay-tg199-unique-1",
    }
    first = client.post("/api/payment/pay", json=payload)
    assert first.status_code == 200
    first_data = first.get_json()
    assert first_data["success"] is True
    assert first_data["reservationId"] is not None

    # Çift gönderimde (aynı idempotencyKey) aynı rezervasyon döner
    second = client.post("/api/payment/pay", json=payload)
    assert second.status_code == 200
    second_data = second.get_json()
    assert second_data["reservationId"] == first_data["reservationId"]
    assert second_data.get("idempotent") is True

    with client.application.app_context():
        row = (
            get_db()
            .execute(
                "SELECT user_id FROM reservations WHERE id = ?",
                (first_data["reservationId"],),
            )
            .fetchone()
        )
        assert row["user_id"] == 42


def test_odeme_page_exposes_api_layer_session_and_error_handlers(client):
    """TG-261..TG-266: /odeme sayfası API katmanı, oturum belirteci ve hata akışını içerir."""
    with client.session_transaction() as sess:
        sess["user_id"] = 7

    resp = client.get("/odeme?seats=A1")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "const CURRENT_USER_ID = 7;" in html
    assert "const PAYMENT_CSRF_TOKEN =" in html
    assert 'credentials: "same-origin"' in html
    assert "X-CSRF-Token" in html
    assert "if (isSubmitting)" in html
    assert 'id="success-reservation-id"' in html
    assert 'id="go-my-tickets-btn" href="/tickets/my-tickets"' in html
    assert 'id="release-seats-btn"' in html
    assert "mapHttpErrorMessage" in html
