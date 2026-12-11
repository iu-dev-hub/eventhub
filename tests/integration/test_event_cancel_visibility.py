"""BR-2.7: Cancelled events remain visible only to owner and admin."""

import pytest

from app.core.db import get_db
from app.events.services import get_event_detail, search_events


@pytest.fixture
def cancelled_event(app):
    with app.app_context():
        db = get_db()
        db.executemany(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, 'x', ?, ?)",
            [
                (101, "owner_visibility@example.com", "organizer", 1),
                (102, "other_visibility@example.com", "organizer", 1),
                (103, "admin_visibility@example.com", "admin", 0),
                (104, "participant_visibility@example.com", "participant", 0),
            ],
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (101, 'Visibility Hall', 'Test Address', 100)"
        )
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, "
            "end_time, capacity, price, status, organizer_id) "
            "VALUES (101, 'Cancelled Visibility Event', 'Education', 101, "
            "'2027-03-10T10:00', '2027-03-10T12:00', 50, 0, 'cancelled', 101)"
        )
        db.commit()
    return app


@pytest.mark.parametrize(
    ("user_id", "role", "visible"),
    [
        (None, None, False),
        (104, "participant", False),
        (102, "organizer", False),
        (101, "organizer", True),
        (103, "admin", True),
    ],
)
def test_cancelled_event_detail_visibility(cancelled_event, user_id, role, visible):
    with cancelled_event.app_context():
        event = get_event_detail(get_db(), 101, user_id=user_id, user_role=role)
        assert (event is not None) is visible
        if visible:
            assert event["status"] == "cancelled"


@pytest.mark.parametrize(
    ("user_id", "role", "visible"),
    [
        (None, None, False),
        (104, "participant", False),
        (102, "organizer", False),
        (101, "organizer", True),
        (103, "admin", True),
    ],
)
def test_cancelled_event_search_visibility(cancelled_event, user_id, role, visible):
    with cancelled_event.app_context():
        events = search_events(get_db(), user_id=user_id, user_role=role)
        assert (101 in {event["id"] for event in events}) is visible


@pytest.mark.parametrize(
    ("user_id", "role", "status_code"),
    [
        (None, None, 404),
        (104, "participant", 404),
        (102, "organizer", 404),
        (101, "organizer", 200),
        (103, "admin", 200),
    ],
)
def test_cancelled_event_detail_http(cancelled_event, user_id, role, status_code):
    client = cancelled_event.test_client()
    if user_id is not None:
        with client.session_transaction() as session:
            session["user_id"] = user_id
            session["user_role"] = role
    response = client.get("/events/101", headers={"Accept": "application/json"})
    assert response.status_code == status_code
    if status_code == 200:
        assert response.get_json()["status"] == "cancelled"
