"""Ödeme rotaları için sınır durumları ve hata yakalama entegrasyon testleri (TG-280)."""

import sqlite3

import pytest

from app import create_app
from app.core.db import init_db
from app.payments import services


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Her test için temiz veritabanı ve log dosyasıyla test istemcisi."""
    monkeypatch.setattr(services, "LOG_FILE", tmp_path / "payment_logs.json")
    services.clear_failed_attempts()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})
    with app.app_context():
        init_db()
    test_client = app.test_client()
    with test_client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["user_email"] = "test@eventhub.local"
        sess["user_role"] = "participant"
    return test_client


@pytest.mark.parametrize("endpoint", ["/api/seats/lock", "/api/seats/unlock"])
@pytest.mark.parametrize(
    "payload",
    [
        {},  # Eksik seats alanı
        {"seats": []},  # Sınır: boş koltuk listesi
        {"seats": "A1"},  # Geçersiz tür: liste yerine metin
        {"seats": ["A1", 123]},  # Geçersiz öğe türü: listede tam sayı
    ],
)
def test_seat_endpoints_reject_invalid_seats_payload(client, endpoint, payload):
    """Geçersiz koltuk listesi gönderildiğinde HTTP 400 döner."""
    resp = client.post(endpoint, json=payload)
    assert resp.status_code == 400
    assert resp.get_json()["success"] is False


def test_seats_status_accepts_getlist_and_json_body(client):
    """Koltuk durumu uç noktası çoklu sorgu parametresi ve JSON gövdesini destekler."""
    client.post("/api/seats/lock", json={"seats": ["C1"]})

    # İlk seats parametresi boş olduğunda getlist("seats") kolu çalışır
    resp_getlist = client.get("/api/seats/status?seats=&seats=C1")
    assert resp_getlist.status_code == 200
    data_list = resp_getlist.get_json()
    assert data_list["success"] is True
    assert [s["seat_code"] for s in data_list["seats"]] == ["", "C1"]

    # JSON gövdesi ile özel event_id sorgusu
    resp_json = client.get(
        "/api/seats/status",
        json={"seats": ["D1", "D2"], "event_id": 9},
    )
    assert resp_json.status_code == 200
    data_json = resp_json.get_json()
    assert data_json["event_id"] == 9
    assert [s["seat_code"] for s in data_json["seats"]] == ["D1", "D2"]
    assert all(s["status"] == "available" for s in data_json["seats"])


def test_payments_blueprint_handles_sqlite_error_as_500(client, monkeypatch):
    """Veritabanı hatası yakalandığında iç detay sızdırılmadan HTTP 500 döner."""

    def raise_db_error(*_args, **_kwargs):
        raise sqlite3.Error("disk error")

    monkeypatch.setattr(services, "get_seats_status", raise_db_error)
    resp = client.get("/api/seats/status")
    assert resp.status_code == 500
    body = resp.get_json()
    assert body["success"] is False
    assert body["message"] == "Veritabanı hatası, lütfen tekrar deneyin."
    assert "disk error" not in body["message"]
