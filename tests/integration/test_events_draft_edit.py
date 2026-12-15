"""Taslak etkinlik düzenleme UI ve yetki entegrasyon testleri (BR-1.5, BR-2.2–2.4)."""

import pytest

from app.core.db import get_db

HTML_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
JSON_HEADERS = {"Accept": "application/json"}


@pytest.fixture
def edit_event_app(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) VALUES "
            "(1, 'owner_ee@example.com', 'x', 'organizer', 1), "
            "(2, 'other_ee@example.com', 'x', 'organizer', 1), "
            "(3, 'pending_ee@example.com', 'x', 'organizer', 0), "
            "(4, 'admin_ee@example.com', 'x', 'admin', 0), "
            "(5, 'part_ee@example.com', 'x', 'participant', 0)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) VALUES "
            "(1, 'Ana Salon', 'Beyazıt', 100), "
            "(2, 'Küçük Salon', 'Vezneciler', 40)"
        )
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES "
            "(10, 'Taslak Seminer', 'Eğitim', 1, '2027-05-10T10:00', '2027-05-10T12:00', "
            "60, 75.5, 'draft', 1), "
            "(11, 'Yayındaki Konser', 'Konser', 1, '2027-05-10T14:00', '2027-05-10T16:00', "
            "80, 150, 'published', 1), "
            "(12, 'İptal Konferans', 'Konferans', 1, '2027-05-11T10:00', '2027-05-11T12:00', "
            "50, 0, 'cancelled', 1)"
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


def test_detail_shows_edit_button_only_for_approved_draft_owner(edit_event_app, client):
    _login(client, 1, "organizer")
    draft_html = client.get("/events/10", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/10/edit" in draft_html
    assert "Etkinliği Düzenle" in draft_html

    pub_html = client.get("/events/11", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/11/edit" not in pub_html

    can_html = client.get("/events/12", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/12/edit" not in can_html

    # Admin taslak detayını görür ama düzenleme butonu görmez
    _login(client, 4, "admin")
    admin_html = client.get("/events/10", headers=HTML_HEADERS).get_data(as_text=True)
    assert "/events/10/edit" not in admin_html


def test_owner_can_open_prefilled_edit_form_and_save_changes(edit_event_app, client):
    _login(client, 1, "organizer")
    get_res = client.get("/events/10/edit", headers=HTML_HEADERS)
    get_body = get_res.get_data(as_text=True)

    assert get_res.status_code == 200
    assert 'value="Taslak Seminer"' in get_body
    assert 'value="60"' in get_body
    assert 'value="75.50"' in get_body

    post_res = client.post(
        "/events/10/edit",
        data={
            "title": "Güncel Seminer",
            "category": "Konferans",
            "venue_id": "2",
            "start_time": "2027-05-12T09:00",
            "end_time": "2027-05-12T11:00",
            "capacity": "35",
            "price": "0",
        },
        headers=HTML_HEADERS,
    )
    assert post_res.status_code == 302
    assert post_res.headers["Location"].endswith("/events/10")
    assert ("success", "Etkinlik bilgileri başarıyla güncellendi.") in _flashes(client)

    with edit_event_app.app_context():
        ev = get_db().execute(
            "SELECT title, category, venue_id, capacity, price, status FROM events WHERE id = 10"
        ).fetchone()
    assert dict(ev) == {
        "title": "Güncel Seminer",
        "category": "Konferans",
        "venue_id": 2,
        "capacity": 35,
        "price": 0.0,
        "status": "draft",
    }


def test_unauthorized_users_cannot_edit_event(edit_event_app, client):
    payload = {
        "title": "Yetkisiz",
        "category": "Eğitim",
        "venue_id": "1",
        "start_time": "2027-05-10T10:00",
        "end_time": "2027-05-10T12:00",
        "capacity": "30",
        "price": "10",
    }

    assert client.get("/events/10/edit", headers=HTML_HEADERS).status_code == 401

    for uid, role in [(2, "organizer"), (3, "organizer"), (4, "admin"), (5, "participant")]:
        _login(client, uid, role)
        assert client.get("/events/10/edit", headers=HTML_HEADERS).status_code == 403
        res = client.post("/events/10/edit", data=payload, headers=HTML_HEADERS)
        assert res.status_code == 403

    with edit_event_app.app_context():
        title = get_db().execute("SELECT title FROM events WHERE id = 10").fetchone()[0]
    assert title == "Taslak Seminer"


def test_published_and_cancelled_events_rejected_on_edit_route(edit_event_app, client):
    _login(client, 1, "organizer")

    pub_json = client.post("/events/11/edit", json={"title": "X"}, headers=JSON_HEADERS)
    assert pub_json.status_code == 409

    can_json = client.post("/events/12/edit", json={"title": "X"}, headers=JSON_HEADERS)
    assert can_json.status_code == 409

    pub_html = client.get("/events/11/edit", headers=HTML_HEADERS)
    assert pub_html.status_code == 302
    assert pub_html.headers["Location"].endswith("/events/11")


def test_edit_overlap_and_capacity_errors_keep_original_draft(edit_event_app, client):
    _login(client, 1, "organizer")

    # Çakışma (Salon 1, 14:30-15:30 -> id=11 ile çakışır)
    overlap_res = client.post(
        "/events/10/edit",
        data={
            "title": "Çakışan",
            "category": "Eğitim",
            "venue_id": "1",
            "start_time": "2027-05-10T14:30",
            "end_time": "2027-05-10T15:30",
            "capacity": "50",
            "price": "10",
        },
        headers=HTML_HEADERS,
    )
    assert overlap_res.status_code == 302
    assert overlap_res.headers["Location"].endswith("/events/10/edit")
    assert any(cat == "error" and "başka bir etkinlik var" in m for cat, m in _flashes(client))

    # Kapasite aşımı (Salon 2 kapasite 40, girilen 45)
    cap_res = client.post(
        "/events/10/edit",
        data={
            "title": "Taşan",
            "category": "Eğitim",
            "venue_id": "2",
            "start_time": "2027-05-12T10:00",
            "end_time": "2027-05-12T12:00",
            "capacity": "45",
            "price": "10",
        },
        headers=HTML_HEADERS,
    )
    assert cap_res.status_code == 302
    assert cap_res.headers["Location"].endswith("/events/10/edit")

    with edit_event_app.app_context():
        title = get_db().execute("SELECT title FROM events WHERE id = 10").fetchone()[0]
    assert title == "Taslak Seminer"
