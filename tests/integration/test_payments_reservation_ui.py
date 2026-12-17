"""Koltuksuz rezervasyon tabanlı ödeme ekranı testleri (TG-332)."""

import pytest

from app import create_app
from app.core.db import get_db, init_db
from app.payments import services


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "LOG_FILE", tmp_path / "payment_logs.json")
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test_res_ui.db")})
    with app.app_context():
        init_db()
    return app.test_client()


def test_payments_with_valid_reservation_hides_no_seats_warning_and_shows_summary(client):
    """TG-332: Geçerli reservation_id ile /payments/ açılınca uyarı gizlenir ve özet görünür."""
    with client.application.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (1, 'org@example.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Ana Salon', 'İstanbul', 100)"
        )
        db.execute(
            "INSERT INTO events "
            "(id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (10, 'Klasik Müzik Akşamı', 'Müzik', 1, '2026-12-28T20:00:00', "
            "'2026-12-28T22:00:00', 100, 250, 'published', 1)"
        )
        db.execute(
            "INSERT INTO payments (id, amount, card_last4, success, message, seats, created_at) "
            "VALUES (1, 500, '4242', 1, 'OK', '[]', '2026-12-17T20:00:00')"
        )
        db.execute(
            "INSERT INTO reservations "
            "(id, payment_id, event_id, user_id, ticket_code, status, created_at) "
            "VALUES (55, 1, 10, 1, 'T00055', 'pending', '2026-12-17T20:00:00')"
        )
        db.commit()

    resp = client.get("/payments/?reservation_id=55&quantity=2")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert 'id="no-seats-warning" class="alert alert-warning d-none"' in html
    assert 'id="payment-content" class="row g-3 g-md-4 "' in html
    assert "Klasik Müzik Akşamı (#10)" in html
    assert "#55" in html
    assert "2 adet" in html
    assert "250 TL" in html
    assert "500 TL" in html


def test_payments_with_invalid_reservation_redirects_to_tickets(client):
    """TG-332: Geçersiz reservation_id ile erişimde /tickets/ ekranına yönlendirir."""
    paths = (
        "/payments/?reservation_id=99999",
        "/payments/?reservation_id=abc",
        "/odeme?reservation_id=99999",
    )
    for path in paths:
        resp = client.get(path)
        assert resp.status_code == 302
        assert "/tickets/" in resp.headers["Location"]
