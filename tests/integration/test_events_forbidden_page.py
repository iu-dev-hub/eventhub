"""Onaysız organizatör için Events HTML/JSON 403 ayrımı."""

import pytest

from app.core.db import get_db


@pytest.fixture
def unapproved_organizer(app, client):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, ?, 'organizer', 0)",
            (4242, "unapproved-403@example.com", "test-hash"),
        )
        db.commit()

    with client.session_transaction() as sess:
        sess["user_id"] = 4242
        sess["user_email"] = "unapproved-403@example.com"
        sess["user_role"] = "organizer"


@pytest.mark.parametrize("method", ["get", "post"])
def test_unapproved_organizer_browser_receives_html_403(unapproved_organizer, client, method):
    response = getattr(client, method)("/events/create", headers={"Accept": "text/html"})
    assert response.status_code == 403
    assert response.mimetype == "text/html"
    page = response.get_data(as_text=True)
    assert "erişim yetkiniz bulunmuyor" in page
    assert "yönetici onaylı organizatör olmalısınız" in page
    assert 'href="/events/"' in page
    assert 'href="/accounts/login"' in page


@pytest.mark.parametrize("method", ["get", "post"])
def test_unapproved_organizer_api_receives_json_403(unapproved_organizer, client, method):
    response = getattr(client, method)(
        "/events/create", headers={"Accept": "application/json"}
    )
    assert response.status_code == 403
    assert response.is_json
    assert "yönetici onaylı organizatör olmalısınız" in response.get_json()["error"]


def test_html_403_does_not_create_event(unapproved_organizer, app, client):
    response = client.post(
        "/events/create",
        headers={"Accept": "text/html"},
        data={"title": "Yetkisiz etkinlik"},
    )
    assert response.status_code == 403
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
