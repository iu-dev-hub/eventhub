"""BR-2.7: POST /events/<id>/delete rota, yetki, arayüz ve iptal uyumluluğu entegrasyon testleri."""

import pytest

from app.core.db import get_db

HTML_HEADERS = {"Accept": "text/html"}
JSON_HEADERS = {"Accept": "application/json"}


def _login(client, user_id, role):
    with client.session_transaction() as sess:
        sess.clear()
        sess["user_id"] = user_id
        sess["user_email"] = f"user{user_id}@example.com"
        sess["user_role"] = role


def _flashes(client):
    with client.session_transaction() as sess:
        return list(sess.get("_flashes", []))


@pytest.fixture
def seeded_app(app):
    with app.app_context():
        db = get_db()
        db.executemany(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, 'hash', ?, ?)",
            [
                (10, "owner@example.com", "organizer", 1),
                (11, "other@example.com", "organizer", 1),
                (12, "pending@example.com", "organizer", 0),
                (13, "participant@example.com", "participant", 0),
                (14, "admin@example.com", "admin", 0),
            ],
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Merkez Salon', 'Beyazıt, İstanbul', 150)"
        )
        db.executemany(
            "INSERT INTO events "
            "(id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (?, ?, ?, 1, '2027-07-15T14:00', '2027-07-15T16:00', 100, 120.0, ?, 10)",
            [
                (100, "Biletsiz Taslak Etkinlik", "Eğitim", "draft"),
                (101, "Biletli Yayında Etkinlik", "Konser", "published"),
                (102, "Biletsiz Yayında Etkinlik", "Konferans", "published"),
                (103, "Rezervasyonlu Etkinlik", "Konser", "published"),
                (104, "İptal Edilmiş Etkinlik", "Konser", "cancelled"),
            ],
        )
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
            "VALUES (501, 101, 13, 'paid', '2026-12-17T10:00:00')"
        )
        db.execute(
            "INSERT INTO payments (id, amount, card_last4, success, message, seats, created_at) "
            "VALUES (601, 120.0, '4242', 1, 'OK', '[\"B1\"]', '2026-12-17T10:00:00')"
        )
        db.execute(
            "INSERT INTO reservations (id, payment_id, event_id, user_id, status, created_at) "
            "VALUES (701, 601, 103, 13, 'confirmed', '2026-12-17T10:00:00')"
        )
        db.commit()
    return app


def test_owner_can_delete_unlinked_draft_via_html_and_published_via_json(seeded_app, client):
    _login(client, 10, "organizer")

    # HTML POST ile biletsiz taslak silinir
    resp_html = client.post("/events/100/delete", headers=HTML_HEADERS)
    assert resp_html.status_code == 302
    assert resp_html.headers["Location"].endswith("/events/")
    assert any(
        cat == "success" and "başarıyla silindi" in msg for cat, msg in _flashes(client)
    )

    # JSON POST ile biletsiz yayınlanmış etkinlik silinir
    resp_json = client.post("/events/102/delete", headers=JSON_HEADERS)
    assert resp_json.status_code == 200
    assert "silindi" in resp_json.get_json()["message"].lower()

    with seeded_app.app_context():
        db = get_db()
        assert db.execute("SELECT 1 FROM events WHERE id = 100").fetchone() is None
        assert db.execute("SELECT 1 FROM events WHERE id = 102").fetchone() is None


def test_ticketed_and_reserved_events_cannot_be_deleted_but_can_be_cancelled(seeded_app, client):
    _login(client, 10, "organizer")

    # Biletli etkinlik -> JSON 409 ve HTML flash hata
    resp_ticket_json = client.post("/events/101/delete", headers=JSON_HEADERS)
    assert resp_ticket_json.status_code == 409
    assert "bilet" in resp_ticket_json.get_json()["error"].lower()

    resp_ticket_html = client.post("/events/101/delete", headers=HTML_HEADERS)
    assert resp_ticket_html.status_code == 302
    assert resp_ticket_html.headers["Location"].endswith("/events/101")
    assert any(cat == "error" and "bilet" in msg.lower() for cat, msg in _flashes(client))

    # Rezervasyon/ödemeli etkinlik -> JSON 409
    resp_res_json = client.post("/events/103/delete", headers=JSON_HEADERS)
    assert resp_res_json.status_code == 409
    assert "rezervasyon" in resp_res_json.get_json()["error"].lower()

    # İptal edilmiş etkinlik -> JSON 409
    resp_can_json = client.post("/events/104/delete", headers=JSON_HEADERS)
    assert resp_can_json.status_code == 409

    # Biletli yayınlanmış etkinlik silinemese de iptal edilebilir ve bilet kaydı korunur (BR-2.7)
    cancel_resp = client.post("/events/101/cancel", headers=JSON_HEADERS)
    assert cancel_resp.status_code == 200
    assert cancel_resp.get_json()["event"]["status"] == "cancelled"

    with seeded_app.app_context():
        db = get_db()
        assert db.execute("SELECT status FROM events WHERE id = 101").fetchone()[0] == "cancelled"
        assert db.execute("SELECT status FROM tickets WHERE id = 501").fetchone()[0] == "paid"
        assert db.execute("SELECT status FROM events WHERE id = 103").fetchone()[0] == "published"
        assert db.execute("SELECT COUNT(*) FROM payments WHERE id = 601").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM reservations WHERE id = 701").fetchone()[0] == 1


def test_delete_event_authorization_and_get_method_blocked(seeded_app, client):
    # Anonim -> 401
    assert client.post("/events/100/delete", headers=JSON_HEADERS).status_code == 401

    # Katılımcı ve admin -> 403
    for uid, role in [(13, "participant"), (14, "admin")]:
        _login(client, uid, role)
        assert client.post("/events/100/delete", headers=JSON_HEADERS).status_code == 403

    # Başka onaylı organizatör ve onaysız organizatör -> JSON 403, HTML 302+flash
    for uid in (11, 12):
        _login(client, uid, "organizer")
        assert client.post("/events/100/delete", headers=JSON_HEADERS).status_code == 403
        html_resp = client.post("/events/100/delete", headers=HTML_HEADERS)
        assert html_resp.status_code == 302
        assert any(cat == "error" for cat, _ in _flashes(client))

    # GET isteği silme yapamaz (405)
    _login(client, 10, "organizer")
    assert client.get("/events/100/delete", headers=HTML_HEADERS).status_code == 405

    # Olmayan etkinlik -> 404
    assert client.post("/events/99999/delete", headers=JSON_HEADERS).status_code == 404

    with seeded_app.app_context():
        assert get_db().execute("SELECT 1 FROM events WHERE id = 100").fetchone() is not None


def test_delete_button_visibility_and_confirm_dialog_in_ui(seeded_app, client):
    # Sahip onaylı organizatör: biletsiz taslakta silme butonu ve onay penceresi görünür
    _login(client, 10, "organizer")
    draft_html = client.get("/events/100", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/100/delete" in draft_html
    assert "Etkinliği Sil" in draft_html
    assert "confirm(" in draft_html

    index_html = client.get("/events/", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/100/delete" in index_html

    # Biletli yayınlanmış etkinlikte silme butonu gizli, iptal butonu görünür
    ticketed_html = client.get("/events/101", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/101/delete" not in ticketed_html
    assert "/events/101/cancel" in ticketed_html

    # İptal edilmiş etkinlikte silme butonu gizli
    cancelled_html = client.get("/events/104", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/104/delete" not in cancelled_html

    # Admin ve katılımcı hiçbir zaman silme butonunu görmez
    for uid, role in [(14, "admin"), (13, "participant")]:
        _login(client, uid, role)
        page_html = client.get("/events/102", headers=HTML_HEADERS).get_data(as_text=True)
        assert "/events/102/delete" not in page_html
