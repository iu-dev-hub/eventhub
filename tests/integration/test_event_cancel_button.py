"""Cancellation button visibility tests for Events detail HTML."""

import pytest

from app.core.db import get_db


@pytest.fixture
def cancel_ui_event(app):
    with app.app_context():
        db = get_db()
        for uid, role, approved in (
            (10, "organizer", 1),
            (11, "organizer", 1),
            (12, "organizer", 0),
            (13, "admin", 1),
        ):
            db.execute(
                "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
                "VALUES (?, ?, 'hash', ?, ?)",
                (uid, f"cancel_ui_{uid}@example.com", role, approved),
            )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Cancel UI Test Hall', 'Address', 100)"
        )
        for eid, status, owner in ((1, "published", 10), (2, "draft", 10), (3, "published", 12)):
            db.execute(
                "INSERT INTO events (id, title, category, venue_id, start_time, "
                "end_time, capacity, price, status, organizer_id) "
                "VALUES (?, 'Cancel UI Event', 'Music', 1, "
                "'2027-01-20T10:00', '2027-01-20T12:00', 50, 0, ?, ?)",
                (eid, status, owner),
            )
        db.commit()


def _login(client, user_id, role):
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["user_role"] = role
        session["user_email"] = f"cancel_ui_{user_id}@example.com"


def _detail(client, event_id):
    return client.get(f"/events/{event_id}", headers={"Accept": "text/html"})


def test_approved_owner_sees_cancel_button(cancel_ui_event, client):
    _login(client, 10, "organizer")
    response = _detail(client, 1)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Etkinliği İptal Et" in html
    assert 'action="/events/1/cancel"' in html
    assert 'method="post"' in html


def test_owner_draft_does_not_show_cancel_button(cancel_ui_event, client):
    _login(client, 10, "organizer")
    response = _detail(client, 2)
    assert response.status_code == 200
    assert "Etkinliği İptal Et" not in response.get_data(as_text=True)


def test_other_organizer_cannot_see_cancel_button(cancel_ui_event, client):
    _login(client, 11, "organizer")
    response = _detail(client, 1)
    assert response.status_code == 200
    assert "Etkinliği İptal Et" not in response.get_data(as_text=True)


def test_admin_cannot_see_cancel_button(cancel_ui_event, client):
    _login(client, 13, "admin")
    response = _detail(client, 1)
    assert response.status_code == 200
    assert "Etkinliği İptal Et" not in response.get_data(as_text=True)


def test_anonymous_cannot_see_cancel_button(cancel_ui_event, client):
    response = _detail(client, 1)
    assert response.status_code == 200
    assert "Etkinliği İptal Et" not in response.get_data(as_text=True)


def test_unapproved_owner_cannot_see_cancel_button(cancel_ui_event, client):
    _login(client, 12, "organizer")
    response = _detail(client, 3)
    assert response.status_code == 200
    assert "Etkinliği İptal Et" not in response.get_data(as_text=True)


def test_revoked_approval_hides_cancel_button(cancel_ui_event, client, app):
    _login(client, 10, "organizer")
    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET organizer_approved = 0 WHERE id = 10")
        db.commit()
    response = _detail(client, 1)
    assert response.status_code == 200
    assert "Etkinliği İptal Et" not in response.get_data(as_text=True)
