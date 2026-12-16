"""TG-313: Salon oluşturma UI ve HTML iptal hata dalları entegrasyon testleri (BR-2.1, BR-2.7)."""

import pytest

from app.core.db import get_db

HTML_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
JSON_HEADERS = {"Accept": "application/json"}


def _seed_users_and_events(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) VALUES "
            "(1, 'admin_ui@example.com', 'x', 'admin', 0), "
            "(2, 'owner_ui@example.com', 'x', 'organizer', 1), "
            "(3, 'other_ui@example.com', 'x', 'organizer', 1), "
            "(4, 'pending_ui@example.com', 'x', 'organizer', 0), "
            "(5, 'participant_ui@example.com', 'x', 'participant', 0)"
        )
        db.commit()


def _login(client, user_id, role, email=None):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_role"] = role
        sess["user_email"] = email or f"user{user_id}@example.com"


def _flashes(client):
    with client.session_transaction() as sess:
        return list(sess.get("_flashes", []))


def _venue_rows(app):
    with app.app_context():
        return get_db().execute(
            "SELECT id, name, address, capacity FROM venues ORDER BY id"
        ).fetchall()


def _make_events_legacy(db):
    """Test DB'sinde events tablosunu 'cancelled' olmayan eski CHECK kısıtına döndürür."""
    ddl = db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='events'"
    ).fetchone()[0]
    assert "CHECK (status IN ('draft', 'published', 'cancelled'))" in ddl
    db.commit()
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        db.execute("BEGIN IMMEDIATE")
        legacy_ddl = ddl.replace(
            "CHECK (status IN ('draft', 'published', 'cancelled'))",
            "CHECK (status IN ('draft', 'published'))",
            1,
        ).replace("CREATE TABLE events", "CREATE TABLE events_legacy", 1)
        db.execute(legacy_ddl)
        db.execute("INSERT INTO events_legacy SELECT * FROM events")
        db.execute("DROP TABLE events")
        db.execute("ALTER TABLE events_legacy RENAME TO events")
        db.execute("CREATE INDEX idx_events_organizer_id ON events(organizer_id)")
        db.execute("CREATE INDEX idx_events_status ON events(status)")
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys = ON")


@pytest.fixture
def venue_ui_app(app):
    _seed_users_and_events(app)
    return app


@pytest.fixture
def cancel_html_app(app):
    _seed_users_and_events(app)
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'İptal UI Salonu', 'Beyazıt, İstanbul', 120)"
        )
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES "
            "(1, 'Yayındaki Seminer', 'Eğitim', 1, '2027-05-10T10:00', "
            "'2027-05-10T12:00', 80, 100, 'published', 2), "
            "(2, 'Taslak Seminer', 'Eğitim', 1, '2027-05-11T10:00', "
            "'2027-05-11T12:00', 50, 0, 'draft', 2), "
            "(3, 'Onaysız Sahip Yayında', 'Eğitim', 1, '2027-05-12T10:00', "
            "'2027-05-12T12:00', 60, 50, 'published', 4)"
        )
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
            "VALUES (10, 1, 5, 'paid', '2026-12-10T10:00:00')"
        )
        db.commit()
    return app


# ---------------------------------------------------------------------------
# Salon Oluşturma UI (GET/POST /events/venues/create) ve Liste Görünürlüğü
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/events/venues/create", "/events/venues/create/"])
def test_admin_can_open_create_venue_ui_page(venue_ui_app, client, path):
    _login(client, 1, "admin")
    response = client.get(path, headers=HTML_HEADERS)
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Salon Oluştur" in body
    assert 'name="name"' in body
    assert 'name="address"' in body
    assert 'name="capacity"' in body
    assert "Salonu Kaydet" in body


def test_create_venue_ui_anonymous_gets_401_html_and_json(venue_ui_app, client):
    html_res = client.get("/events/venues/create", headers=HTML_HEADERS)
    assert html_res.status_code == 401
    assert "text/html" in html_res.content_type
    assert "Bu sayfaya erişim yetkiniz bulunmuyor" in html_res.get_data(as_text=True)

    json_res = client.get("/events/venues/create", headers=JSON_HEADERS)
    assert json_res.status_code == 401
    assert json_res.is_json


@pytest.mark.parametrize(
    ("user_id", "role"),
    [(2, "organizer"), (5, "participant")],
)
def test_create_venue_ui_non_admin_gets_403_html_and_json(venue_ui_app, client, user_id, role):
    _login(client, user_id, role)

    html_res = client.get("/events/venues/create", headers=HTML_HEADERS)
    assert html_res.status_code == 403
    assert "text/html" in html_res.content_type
    assert "Bu sayfaya erişim yetkiniz bulunmuyor" in html_res.get_data(as_text=True)

    json_res = client.get("/events/venues/create", headers=JSON_HEADERS)
    assert json_res.status_code == 403
    assert json_res.is_json


def test_admin_create_venue_ui_success_redirects_and_renders_in_list(venue_ui_app, client):
    _login(client, 1, "admin")
    response = client.post(
        "/events/venues/create",
        data={
            "name": "  Merkez Konferans Salonu  ",
            "address": "  Beyazıt Meydanı No:1  ",
            "capacity": "250",
        },
        headers=HTML_HEADERS,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/venues")
    assert ("success", "Salon başarıyla kaydedildi.") in _flashes(client)

    rows = _venue_rows(venue_ui_app)
    assert len(rows) == 1
    assert rows[0]["name"] == "Merkez Konferans Salonu"
    assert rows[0]["address"] == "Beyazıt Meydanı No:1"
    assert rows[0]["capacity"] == 250

    list_res = client.get("/events/venues", headers=HTML_HEADERS)
    list_body = list_res.get_data(as_text=True)
    assert list_res.status_code == 200
    assert "Merkez Konferans Salonu" in list_body
    assert "Beyazıt Meydanı No:1" in list_body
    assert "250 Kişi" in list_body


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "address": "Adres 1", "capacity": "50"},
        {"name": "   ", "address": "Adres 1", "capacity": "50"},
        {"name": "Salon A", "address": "", "capacity": "50"},
        {"name": "Salon A", "address": "   ", "capacity": "50"},
        {"name": "Salon A", "address": "Adres 1", "capacity": ""},
    ],
)
def test_admin_create_venue_ui_missing_or_blank_fields_rejected(venue_ui_app, client, payload):
    _login(client, 1, "admin")
    response = client.post("/events/venues/create", data=payload, headers=HTML_HEADERS)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/venues/create")
    assert any(
        category == "error" and "eksiksiz doldurun" in message
        for category, message in _flashes(client)
    )
    assert _venue_rows(venue_ui_app) == []


@pytest.mark.parametrize("bad_capacity", ["0", "-1", "-50", "abc", "12.5"])
def test_admin_create_venue_ui_invalid_capacity_rejected(venue_ui_app, client, bad_capacity):
    _login(client, 1, "admin")
    response = client.post(
        "/events/venues/create",
        data={"name": "Kapasite Test Salonu", "address": "İstanbul", "capacity": bad_capacity},
        headers=HTML_HEADERS,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/venues/create")
    assert any(
        category == "error" and "en az 1 olan geçerli bir tam sayı" in message
        for category, message in _flashes(client)
    )
    assert _venue_rows(venue_ui_app) == []


def test_admin_create_venue_ui_duplicate_name_rejected(venue_ui_app, client):
    _login(client, 1, "admin")
    payload = {"name": "Tekil Salon", "address": "Kadıköy", "capacity": "100"}

    first = client.post("/events/venues/create", data=payload, headers=HTML_HEADERS)
    assert first.status_code == 302
    assert first.headers["Location"].endswith("/events/venues")

    second = client.post(
        "/events/venues/create",
        data={"name": "Tekil Salon", "address": "Farklı Adres", "capacity": "200"},
        headers=HTML_HEADERS,
    )
    assert second.status_code == 302
    assert second.headers["Location"].endswith("/events/venues/create")
    assert ("error", "Bu isimde bir salon zaten mevcut.") in _flashes(client)

    rows = _venue_rows(venue_ui_app)
    assert len(rows) == 1
    assert rows[0]["address"] == "Kadıköy"
    assert rows[0]["capacity"] == 100


def test_admin_create_venue_ui_name_over_max_length_rejected(venue_ui_app, client):
    _login(client, 1, "admin")
    response = client.post(
        "/events/venues/create",
        data={"name": "A" * 101, "address": "İstanbul", "capacity": "50"},
        headers=HTML_HEADERS,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/venues/create")
    assert any(
        category == "error" and "en fazla 100 karakter" in message
        for category, message in _flashes(client)
    )
    assert _venue_rows(venue_ui_app) == []


def test_non_admin_and_anonymous_cannot_post_create_venue_ui(venue_ui_app, client):
    payload = {"name": "Yetkisiz Salon", "address": "Adres", "capacity": "60"}

    anon = client.post("/events/venues/create", data=payload, headers=HTML_HEADERS)
    assert anon.status_code == 401
    assert _venue_rows(venue_ui_app) == []

    _login(client, 2, "organizer")
    org = client.post("/events/venues/create", data=payload, headers=HTML_HEADERS)
    assert org.status_code == 403
    assert _venue_rows(venue_ui_app) == []

    _login(client, 5, "participant")
    part = client.post("/events/venues/create", data=payload, headers=HTML_HEADERS)
    assert part.status_code == 403
    assert _venue_rows(venue_ui_app) == []


def test_venues_list_empty_state_and_admin_button_visibility(venue_ui_app, client):
    anon_body = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "Henüz sisteme kayıtlı bir salon bulunmamaktadır." in anon_body
    assert "+ Yeni Salon Ekle" not in anon_body

    # Oturumda admin rolü taklit edilse bile DB'de admin olmayan kullanıcı butonu görmemeli
    _login(client, 2, "admin")
    spoofed_body = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "+ Yeni Salon Ekle" not in spoofed_body

    _login(client, 1, "admin")
    admin_body = client.get("/events/venues", headers=HTML_HEADERS).get_data(as_text=True)
    assert "+ Yeni Salon Ekle" in admin_body


# ---------------------------------------------------------------------------
# HTML İptal Hata Dalları (POST /events/<id>/cancel, Accept: text/html)
# ---------------------------------------------------------------------------


def _event_and_ticket_state(app, event_id=1):
    with app.app_context():
        db = get_db()
        event_status = db.execute(
            "SELECT status FROM events WHERE id = ?", (event_id,)
        ).fetchone()[0]
        ticket_status = db.execute("SELECT status FROM tickets WHERE id = 10").fetchone()[0]
        return event_status, ticket_status


def test_html_cancel_other_organizer_flashes_error_and_redirects(cancel_html_app, client):
    _login(client, 3, "organizer")
    response = client.post("/events/1/cancel", headers=HTML_HEADERS)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/")
    assert any(
        category == "error" and "etkinlik sahibi" in message
        for category, message in _flashes(client)
    )
    assert _event_and_ticket_state(cancel_html_app, 1) == ("published", "paid")


def test_html_cancel_unapproved_owner_flashes_error_and_redirects(cancel_html_app, client):
    _login(client, 4, "organizer")
    response = client.post("/events/3/cancel", headers=HTML_HEADERS)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/")
    assert any(
        category == "error" and "onaylı" in message for category, message in _flashes(client)
    )
    assert _event_and_ticket_state(cancel_html_app, 3) == ("published", "paid")


def test_html_cancel_missing_event_flashes_not_found_and_redirects(cancel_html_app, client):
    _login(client, 2, "organizer")
    response = client.post("/events/999/cancel", headers=HTML_HEADERS)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/")
    assert ("error", "Etkinlik bulunamadı.") in _flashes(client)


def test_html_cancel_draft_event_flashes_error_and_keeps_draft(cancel_html_app, client):
    _login(client, 2, "organizer")
    response = client.post("/events/2/cancel", headers=HTML_HEADERS)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/")
    assert any(
        category == "error" and "yayınlanmış" in message for category, message in _flashes(client)
    )
    assert _event_and_ticket_state(cancel_html_app, 2) == ("draft", "paid")


def test_html_cancel_already_cancelled_flashes_error_and_redirects(cancel_html_app, client):
    _login(client, 2, "organizer")
    first = client.post("/events/1/cancel", headers=HTML_HEADERS)
    assert first.status_code == 302
    assert any(category == "success" for category, _ in _flashes(client))

    # Önceki flash'ı tüketmek için listeyi aç, sonra tekrar iptal dene
    client.get("/events/", headers=HTML_HEADERS)
    second = client.post("/events/1/cancel", headers=HTML_HEADERS)

    assert second.status_code == 302
    assert second.headers["Location"].endswith("/events/")
    assert any(
        category == "error" and "zaten iptal" in message for category, message in _flashes(client)
    )
    assert _event_and_ticket_state(cancel_html_app, 1) == ("cancelled", "paid")


def test_html_cancel_bad_event_id_flashes_error_and_redirects(cancel_html_app, client):
    _login(client, 2, "organizer")
    response = client.post("/events/0/cancel", headers=HTML_HEADERS)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/")
    assert ("error", "Geçersiz etkinlik kimliği.") in _flashes(client)


def test_html_cancel_legacy_schema_flashes_schema_error_safely(cancel_html_app, client):
    with cancel_html_app.app_context():
        _make_events_legacy(get_db())

    _login(client, 2, "organizer")
    response = client.post("/events/1/cancel", headers=HTML_HEADERS)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/")
    assert any(
        category == "error" and "şema" in message.lower() for category, message in _flashes(client)
    )
    assert _event_and_ticket_state(cancel_html_app, 1) == ("published", "paid")
