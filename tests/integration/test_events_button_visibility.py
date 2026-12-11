"""Events UI: sadece yetkili kullanıcıya işlem butonu gösterilir.

TG-189/TG-190 servislerine dokunmadan arayüz görünürlüğünü doğrular.
"""

import pytest

from app.core.db import get_db


@pytest.fixture
def users(app):
    with app.app_context():
        db = get_db()
        db.executemany(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, 'demo-hash', ?, ?)",
            [
                (21, "participant21@example.com", "participant", 0),
                (22, "organizer22@example.com", "organizer", 0),
                (23, "organizer23@example.com", "organizer", 1),
                (24, "admin24@example.com", "admin", 0),
            ],
        )
        db.commit()
    return app


def _login(client, user_id, user_role):
    with client.session_transaction() as session:
        session.clear()
        session["user_id"] = user_id
        session["user_role"] = user_role


@pytest.mark.parametrize(
    "user_id,role,expected",
    [
        (None, None, False),
        (21, "participant", False),
        (22, "organizer", False),
        (23, "organizer", True),
        (24, "admin", False),
        (21, "organizer", False),
    ],
)
def test_event_create_button_visibility(users, client, user_id, role, expected):
    if user_id is not None:
        _login(client, user_id, role)
    response = client.get("/events/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert ('href="/events/create"' in html) is expected
    assert 'href="/events/venues"' in html


@pytest.mark.parametrize(
    "user_id,role,expected",
    [
        (None, None, False),
        (21, "participant", False),
        (23, "organizer", False),
        (24, "admin", True),
        (21, "admin", False),
    ],
)
def test_venue_create_button_visibility(users, client, user_id, role, expected):
    if user_id is not None:
        _login(client, user_id, role)
    response = client.get("/events/venues")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert ('href="/events/venues/create"' in html) is expected
