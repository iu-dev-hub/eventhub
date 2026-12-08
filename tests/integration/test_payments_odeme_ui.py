"""Ödeme sayfası (/odeme) kullanıcı arayüzü entegrasyon testleri (TG-198, TG-255..TG-260)."""

import pytest

from app import create_app
from app.core.db import get_db, init_db
from app.payments import services


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "LOG_FILE", tmp_path / "payment_logs.json")
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test_odeme.db")})
    with app.app_context():
        init_db()
    return app.test_client()


def test_odeme_without_seats_redirects_to_ticket_selection(client):
    """TG-257: Koltuk seçilmeden /odeme açılırsa koltuk seçim ekranına yönlendirir."""
    for path in ("/odeme", "/odeme/", "/odeme?seats=,,,"):
        resp = client.get(path)
        assert resp.status_code == 302
        assert "/tickets/" in resp.headers["Location"]


def test_odeme_with_seats_renders_page_skeleton_and_summary(client):
    """TG-255, TG-256: /odeme koltuklar seçildiğinde iskelet ve sipariş özetini gösterir."""
    with client.application.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (1, 'org@example.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Ana Salon', 'İstanbul', 120)"
        )
        db.execute(
            "INSERT INTO events "
            "(id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (5, 'Tiyatro Gecesi', 'Sahne', 1, '2026-12-25T19:30:00', "
            "'2026-12-25T21:30:00', 80, 200, 'published', 1)"
        )
        db.commit()

    resp = client.get("/odeme?event_id=5&seats=A1,A2")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "<h1>" not in html  # id="payment-page-title" içerir
    assert '<h1 id="payment-page-title"' in html
    assert "Ödeme" in html
    assert "Sipariş Özeti" in html
    assert "Tiyatro Gecesi" in html
    assert "25.12.2026 19:30" in html
    assert "Koltuk A1" in html
    assert "Koltuk A2" in html
    assert "400 TL" in html


def test_odeme_supports_session_seats_and_repeated_query_params(client):
    """TG-255, TG-256: Oturumda veya tekrarlı sorgu parametresinde koltukları okur."""
    resp_query = client.get("/odeme/?seats=B1&seats=B2")
    assert resp_query.status_code == 200
    html_query = resp_query.get_data(as_text=True)
    assert "Koltuk B1" in html_query
    assert "Koltuk B2" in html_query
    assert "300 TL" in html_query

    with client.session_transaction() as sess:
        sess["selected_seats"] = ["C3"]
    resp_session = client.get("/odeme")
    assert resp_session.status_code == 200
    assert "Koltuk C3" in resp_session.get_data(as_text=True)


def test_odeme_card_form_accessibility_and_button_disabled_initially(client):
    """TG-258, TG-259: Kart formu alanları, doğrulama etiketleri ve pasif buton kuralı bulunur."""
    resp = client.get("/odeme?seats=A1")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert 'autocomplete="cc-name"' in html
    assert 'autocomplete="cc-number"' in html
    assert 'autocomplete="cc-exp"' in html
    assert 'autocomplete="cc-csc"' in html
    assert 'id="card-name-error"' in html
    assert 'id="card-number-error"' in html
    assert 'id="card-expiry-error"' in html
    assert 'id="card-cvv-error"' in html
    assert 'id="submit-btn" class="btn btn-primary w-100 mt-4 payment-submit-btn" disabled' in html


def test_odeme_responsive_layout_classes_present(client):
    """TG-260: Mobil, tablet ve masaüstü için responsive yerleşim sınıfları mevcuttur."""
    resp = client.get("/odeme?seats=A1")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "col-12 col-lg-5 order-1 order-lg-2" in html
    assert "col-12 col-lg-7 order-2 order-lg-1" in html
    assert "overflow-x: clip" in html
