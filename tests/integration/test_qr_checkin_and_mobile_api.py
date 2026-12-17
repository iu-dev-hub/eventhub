"""Entegrasyon testleri: Adım 5 (QR ile Giriş BR-3.6/3.7) ve Adım 6 (Mobile /api delegasyonu)."""

from app import create_app
from app.core.db import get_db, init_db, seed_db
from app.payments import services as payment_services


def _setup_app(tmp_path, monkeypatch):
    monkeypatch.setattr(payment_services, "LOG_FILE", tmp_path / "payment_logs.json")
    payment_services.clear_failed_attempts()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "step56.sqlite")})
    with app.app_context():
        init_db()
        seed_info = seed_db()
    return app, seed_info


def test_qr_checkin_valid_used_cancelled_and_reserved_states(tmp_path, monkeypatch):
    """Adım 5 (BR-3.6, BR-3.7): Geçerli bilet used olur; used/cancelled/reserved reddedilir."""
    app, seed_info = _setup_app(tmp_path, monkeypatch)
    far_id = seed_info["far_event_id"]
    user_id = seed_info["user_id"]

    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
            "VALUES (?, ?, 'paid', 'QR-PAID-1', datetime('now'))",
            (far_id, user_id),
        )
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
            "VALUES (?, ?, 'cancelled', 'QR-CANCEL-1', datetime('now'))",
            (far_id, user_id),
        )
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
            "VALUES (?, ?, 'reserved', 'QR-RES-1', datetime('now'))",
            (far_id, user_id),
        )
        db.commit()

    client = app.test_client()

    # 1. Geçerli (paid) bilet -> used ("Kullanıldı")
    ok_resp = client.post("/tickets/checkin", json={"qr_code": "QR-PAID-1"})
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["success"] is True
    assert ok_resp.get_json()["ticket"]["status"] == "used"

    # 2. Aynı kullanılmış (used) biletle tekrar giriş -> 409
    reuse_resp = client.post("/tickets/checkin", json={"qr_code": "QR-PAID-1"})
    assert reuse_resp.status_code == 409
    assert reuse_resp.get_json()["success"] is False

    # 3. İptal edilmiş (cancelled) biletle giriş -> 409
    cancel_resp = client.post("/tickets/checkin", json={"qr_code": "QR-CANCEL-1"})
    assert cancel_resp.status_code == 409

    # 4. Ödenmemiş (reserved) biletle giriş -> 409
    res_resp = client.post("/tickets/checkin", json={"qr_code": "QR-RES-1"})
    assert res_resp.status_code == 409


def test_mobile_api_endpoints_delegate_to_accounts_and_events(tmp_path, monkeypatch):
    """Adım 6: /api/auth/login ve /api/events iş kuralı tekrarlamadan servislere delege eder."""
    app, seed_info = _setup_app(tmp_path, monkeypatch)
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO events "
            "(title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES ('Gizli Taslak Mobil', 'Teknoloji', ?, "
            "'2027-06-01T10:00', '2027-06-01T12:00', 50, 100, 'draft', ?)",
            (seed_info["venue_id"], seed_info["organizer_id"]),
        )
        db.commit()

    client = app.test_client()
    assert client.get("/api/health").status_code == 200

    # Giriş
    login_resp = client.post(
        "/api/auth/login",
        json={"email": "user@eventhub.local", "password": "User1234"},
    )
    assert login_resp.status_code == 200
    assert login_resp.get_json()["user"]["email"] == "user@eventhub.local"

    # Yalnızca yayındaki etkinlikler dönmeli (draft gizli kalmalı)
    events_resp = client.get("/api/events")
    assert events_resp.status_code == 200
    titles = [ev["title"] for ev in events_resp.get_json()["events"]]
    assert "Erken Kayıt Teknoloji Zirvesi" in titles
    assert "Gizli Taslak Mobil" not in titles
