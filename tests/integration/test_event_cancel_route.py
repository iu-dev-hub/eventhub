"""BR-2.7: HTTP endpoint authorization and data preservation."""

import pytest

from app.core.db import get_db
from app.events.migrations import migrate_events_cancelled_status


def _make_events_legacy(db):
    """Rebuild events with the old CHECK only inside a pytest temporary database."""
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
def cancel_setup(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (1,'owner_cancel@example.com','x','organizer',1), "
            "(2,'other_cancel@example.com','x','organizer',1), "
            "(3,'pending_cancel@example.com','x','organizer',0), "
            "(4,'participant_cancel@example.com','x','participant',0)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1,'Cancel Test Salonu','Adres',50)"
        )
        db.execute(
            "INSERT INTO events (id,title,category,venue_id,start_time,end_time,"
            "capacity,price,status,organizer_id) "
            "VALUES (1,'Yayında','Eğitim',1,'2027-02-01T10:00',"
            "'2027-02-01T11:00',40,20,'published',1), "
            "(2,'Taslak','Eğitim',1,'2027-02-02T10:00',"
            "'2027-02-02T11:00',40,20,'draft',1)"
        )
        db.execute(
            "INSERT INTO tickets (id,event_id,user_id,status,created_at) "
            "VALUES (10,1,4,'paid','2026-12-08T10:00:00')"
        )
        db.commit()
    return app


def login(client, user_id, role="organizer"):
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["user_role"] = role
        session["user_email"] = f"u{user_id}@example.com"


def enable_cancel_in_test_db(app):
    with app.app_context():
        assert migrate_events_cancelled_status(get_db()) is False


def state(app):
    with app.app_context():
        db = get_db()
        event = db.execute("SELECT status FROM events WHERE id=1").fetchone()[0]
        ticket = db.execute("SELECT status FROM tickets WHERE id=10").fetchone()[0]
        return event, ticket


def test_cancel_requires_login(cancel_setup, client):
    response = client.post("/events/1/cancel")
    assert response.status_code == 401
    assert state(cancel_setup) == ("published", "paid")


def test_participant_cannot_cancel(cancel_setup, client):
    login(client, 4, "participant")
    assert client.post("/events/1/cancel").status_code == 403
    assert state(cancel_setup) == ("published", "paid")


def test_other_organizer_cannot_cancel(cancel_setup, client):
    login(client, 2)
    assert client.post("/events/1/cancel").status_code == 403
    assert state(cancel_setup) == ("published", "paid")


def test_unapproved_organizer_cannot_cancel(cancel_setup, client):
    login(client, 3)
    assert client.post("/events/1/cancel").status_code == 403
    assert state(cancel_setup) == ("published", "paid")


def test_legacy_schema_fails_safely(cancel_setup, client):
    with cancel_setup.app_context():
        _make_events_legacy(get_db())
    login(client, 1)
    response = client.post("/events/1/cancel")
    assert response.status_code == 503
    assert "şema" in response.get_json()["error"].lower()
    assert state(cancel_setup) == ("published", "paid")


def test_cancel_success_and_ticket_preserved(cancel_setup, client):
    enable_cancel_in_test_db(cancel_setup)
    login(client, 1)
    response = client.post("/events/1/cancel")
    assert response.status_code == 200
    assert response.get_json()["event"]["status"] == "cancelled"
    assert state(cancel_setup) == ("cancelled", "paid")


def test_repeat_cancel_conflict(cancel_setup, client):
    enable_cancel_in_test_db(cancel_setup)
    login(client, 1)
    assert client.post("/events/1/cancel").status_code == 200
    response = client.post("/events/1/cancel")
    assert response.status_code == 409
    assert state(cancel_setup) == ("cancelled", "paid")


def test_draft_cannot_cancel(cancel_setup, client):
    login(client, 1)
    response = client.post("/events/2/cancel")
    assert response.status_code == 409
    assert "yayınlanmış" in response.get_json()["error"]


def test_missing_event_returns_404(cancel_setup, client):
    login(client, 1)
    assert client.post("/events/999/cancel").status_code == 404


def test_bad_event_id_returns_400(cancel_setup, client):
    login(client, 1)
    assert client.post("/events/0/cancel").status_code == 400


def test_get_cannot_cancel(cancel_setup, client):
    login(client, 1)
    assert client.get("/events/1/cancel").status_code == 405
    assert state(cancel_setup) == ("published", "paid")


def test_html_cancel_redirect_and_flash(cancel_setup, client):
    enable_cancel_in_test_db(cancel_setup)
    login(client, 1)
    response = client.post("/events/1/cancel", headers={"Accept": "text/html"})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/events/")
    with client.session_transaction() as session:
        assert any("iptal edildi" in message for _, message in session.get("_flashes", []))
    assert state(cancel_setup) == ("cancelled", "paid")
