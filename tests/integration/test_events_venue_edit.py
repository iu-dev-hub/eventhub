"""Salon düzenleme UI ve yetki entegrasyon testleri (BR-2.1, BR-2.3)."""

import pytest

from app.core.db import get_db

HTML_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
JSON_HEADERS = {"Accept": "application/json"}


@pytest.fixture
def venue_edit_app(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) VALUES "
            "(1, 'admin_ve@example.com', 'x', 'admin', 0), "
            "(2, 'org_ve@example.com', 'x', 'organizer', 1), "
            "(3, 'part_ve@example.com', 'x', 'participant', 0)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) VALUES "
            "(1, 'Merkez Salon', 'Beyazıt Meydanı No:1', 120), "
            "(2, 'Yan Salon', 'Vezneciler', 60)"
        )
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES "
            "(10, 'Bağlı Etkinlik', 'Eğitim', 1, '2027-03-10T10:00', '2027-03-10T12:00', "
            "90, 50, 'published', 2)"
        )
        db.commit()
    return app


def _login(client, user_id, role):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_role"] = role
        sess["user_email"] = f"u{user_id}@example.com"


def _flashes(client):
    with client.session_transaction() as sess:
        return list(sess.get("_flashes", []))


def test_venues_list_shows_edit_button_only_for_real_admin(venue_edit_app, client):
    anon_html = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/venues/1/edit" not in anon_html

    _login(client, 2, "organizer")
    org_html = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/venues/1/edit" not in org_html

    # Oturumda admin taklit edilse bile DB'de admin değilse buton görünmemeli
    _login(client, 2, "admin")
    spoof_html = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/venues/1/edit" not in spoof_html

    _login(client, 1, "admin")
    admin_html = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/venues/1/edit" in admin_html
    assert "Düzenle" in admin_html


def test_admin_can_open_prefilled_edit_venue_form(venue_edit_app, client):
    _login(client, 1, "admin")
    res = client.get("/events/venues/1/edit", headers=HTML_HEADERS)
    body = res.get_data(as_text=True)

    assert res.status_code == 200
    assert "Salon Düzenle" in body
    assert 'value="Merkez Salon"' in body
    assert "Beyazıt Meydanı No:1" in body
    assert 'value="120"' in body


def test_admin_can_update_venue_and_preserve_event_relation(venue_edit_app, client):
    _login(client, 1, "admin")
    res = client.post(
        "/events/venues/1/edit",
        data={"name": "Merkez Salon Yenilendi", "address": "Fatih Kampüsü", "capacity": "150"},
        headers=HTML_HEADERS,
    )

    assert res.status_code == 302
    assert res.headers["Location"].endswith("/events/venues")
    assert ("success", "Salon bilgileri başarıyla güncellendi.") in _flashes(client)

    with venue_edit_app.app_context():
        db = get_db()
        venue = db.execute("SELECT name, address, capacity FROM venues WHERE id = 1").fetchone()
        event = db.execute("SELECT venue_id, capacity FROM events WHERE id = 10").fetchone()
    assert dict(venue) == {
        "name": "Merkez Salon Yenilendi",
        "address": "Fatih Kampüsü",
        "capacity": 150,
    }
    assert dict(event) == {"venue_id": 1, "capacity": 90}


def test_admin_cannot_lower_capacity_below_linked_event_capacity(venue_edit_app, client):
    _login(client, 1, "admin")
    res = client.post(
        "/events/venues/1/edit",
        data={"name": "Merkez Salon", "address": "Beyazıt", "capacity": "80"},
        headers=HTML_HEADERS,
    )

    assert res.status_code == 302
    assert res.headers["Location"].endswith("/events/venues/1/edit")
    assert any(cat == "error" and "90" in msg for cat, msg in _flashes(client))

    with venue_edit_app.app_context():
        cap = get_db().execute("SELECT capacity FROM venues WHERE id = 1").fetchone()[0]
    assert cap == 120


def test_admin_cannot_rename_venue_to_existing_duplicate_name(venue_edit_app, client):
    _login(client, 1, "admin")
    res = client.post(
        "/events/venues/1/edit",
        data={"name": "Yan Salon", "address": "Beyazıt", "capacity": "120"},
        headers=HTML_HEADERS,
    )

    assert res.status_code == 302
    assert res.headers["Location"].endswith("/events/venues/1/edit")
    assert ("error", "Bu isimde bir salon zaten mevcut.") in _flashes(client)

    with venue_edit_app.app_context():
        name = get_db().execute("SELECT name FROM venues WHERE id = 1").fetchone()[0]
    assert name == "Merkez Salon"


def test_non_admin_and_stale_admin_cannot_edit_venue(venue_edit_app, client):
    payload = {"name": "Hack Salon", "address": "Adres", "capacity": "200"}

    # Anonim
    assert client.get("/events/venues/1/edit", headers=HTML_HEADERS).status_code == 401
    res = client.post("/events/venues/1/edit", data=payload, headers=HTML_HEADERS)
    assert res.status_code == 401

    # Organizatör
    _login(client, 2, "organizer")
    assert client.get("/events/venues/1/edit", headers=HTML_HEADERS).status_code == 403
    res = client.post("/events/venues/1/edit", data=payload, headers=HTML_HEADERS)
    assert res.status_code == 403

    # Katılımcı
    _login(client, 3, "participant")
    assert client.get("/events/venues/1/edit", headers=HTML_HEADERS).status_code == 403
    res = client.post("/events/venues/1/edit", data=payload, headers=HTML_HEADERS)
    assert res.status_code == 403

    # Oturumda admin ama DB'de organizer (güncel olmayan admin yetkisi)
    _login(client, 2, "admin")
    assert client.get("/events/venues/1/edit", headers=HTML_HEADERS).status_code == 403
    res = client.post("/events/venues/1/edit", data=payload, headers=HTML_HEADERS)
    assert res.status_code == 403

    with venue_edit_app.app_context():
        name = get_db().execute("SELECT name FROM venues WHERE id = 1").fetchone()[0]
    assert name == "Merkez Salon"


def test_edit_nonexistent_venue_returns_404(venue_edit_app, client):
    _login(client, 1, "admin")
    assert client.get("/events/venues/999/edit", headers=HTML_HEADERS).status_code == 404
    res = client.post("/events/venues/999/edit", json={"name": "A"}, headers=JSON_HEADERS)
    assert res.status_code == 404


def test_venues_list_shows_delete_button_only_for_real_admin(venue_edit_app, client):
    anon_html = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/venues/1/delete" not in anon_html

    _login(client, 2, "organizer")
    org_html = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/venues/1/delete" not in org_html

    _login(client, 1, "admin")
    admin_html = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/venues/1/delete" in admin_html
    assert "btn-delete-venue" in admin_html


def test_admin_can_delete_unlinked_venue_and_blocked_for_linked_venue(venue_edit_app, client):
    _login(client, 1, "admin")

    # id=1'e bağlı etkinlik var (id=10) -> silinemez
    blocked_json = client.post("/events/venues/1/delete", headers=JSON_HEADERS)
    assert blocked_json.status_code == 409
    assert "bağlı etkinlikler" in blocked_json.get_json()["error"]

    blocked_html = client.post("/events/venues/1/delete", headers=HTML_HEADERS)
    assert blocked_html.status_code == 302
    assert blocked_html.headers["Location"].endswith("/events/venues")
    assert any(cat == "error" and "bağlı etkinlikler" in msg for cat, msg in _flashes(client))

    # id=2'ye bağlı etkinlik yok -> güvenle silinir
    ok_html = client.post("/events/venues/2/delete", headers=HTML_HEADERS)
    assert ok_html.status_code == 302
    assert ok_html.headers["Location"].endswith("/events/venues")
    assert ("success", "Salon başarıyla silindi.") in _flashes(client)

    with venue_edit_app.app_context():
        db = get_db()
        assert db.execute("SELECT id FROM venues WHERE id = 1").fetchone() is not None
        assert db.execute("SELECT id FROM venues WHERE id = 2").fetchone() is None
        assert db.execute("SELECT id FROM events WHERE id = 10").fetchone() is not None


def test_non_admin_and_stale_admin_cannot_delete_venue(venue_edit_app, client):
    assert client.post("/events/venues/2/delete", headers=JSON_HEADERS).status_code == 401

    for uid, role in [(2, "organizer"), (3, "participant"), (2, "admin")]:
        _login(client, uid, role)
        assert client.post("/events/venues/2/delete", headers=JSON_HEADERS).status_code == 403

    _login(client, 1, "admin")
    assert client.get("/events/venues/2/delete", headers=HTML_HEADERS).status_code == 405
    assert client.post("/events/venues/999/delete", headers=JSON_HEADERS).status_code == 404

    with venue_edit_app.app_context():
        assert get_db().execute("SELECT id FROM venues WHERE id = 2").fetchone() is not None
