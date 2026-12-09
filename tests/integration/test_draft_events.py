"""Events taslak etkinlik entegrasyon testleri (PB-08, BR-1.5, BR-2.2)."""

import pytest

from app.core.db import get_db

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def setup_test_db(app):
    """Her testte izole DB'ye salon ve iki farklı rolde kullanıcı ekle."""
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) VALUES (?, ?, ?, ?)",
            (1, "Ana Salon", "Ankara", 100),
        )
        db.executemany(
            "INSERT INTO users "
            "(id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (1, "organizer-draft@example.com", "hash", "organizer", 1),
                (2, "participant-draft@example.com", "hash", "participant", 0),
            ],
        )
        db.commit()


def _login(client, user_id, role):
    """Flask test istemcisinde kullanıcı oturumu oluştur."""
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["user_role"] = role
        session["user_email"] = f"test{user_id}@example.com"


def _draft_data():
    return {
        "title": "Taslak Seminer",
        "category": "Eğitim",
        "venue_id": "1",
        "start_time": "2026-12-15T10:00",
        "end_time": "2026-12-15T12:00",
        "capacity": "50",
        "price": "0",
    }


def test_approved_organizer_can_save_draft_event(app, client):
    """Onaylı organizatör POST isteğiyle taslak kaydedebilmeli."""
    _login(client, 1, "organizer")

    response = client.post("/events/create", data=_draft_data())

    assert response.status_code == 302
    with app.app_context():
        event = (
            get_db()
            .execute(
                "SELECT title, status, organizer_id, venue_id, capacity, price "
                "FROM events WHERE title = ?",
                ("Taslak Seminer",),
            )
            .fetchone()
        )
        assert event is not None
        assert event["status"] == "draft"
        assert event["organizer_id"] == 1
        assert event["venue_id"] == 1
        assert event["capacity"] == 50
        assert event["price"] == 0


def test_unauthorized_user_cannot_save_draft_event(app, client):
    """Katılımcı POST ile taslak oluşturamamalı ve veritabanı değişmemeli."""
    _login(client, 2, "participant")

    response = client.post("/events/create", data=_draft_data())

    assert response.status_code == 403
    with app.app_context():
        count = get_db().execute("SELECT COUNT(*) FROM events").fetchone()[0]
        assert count == 0


def test_saved_draft_event_can_be_queried_from_database(app):
    """Taslak etkinlik kalıcı alanlarıyla SQLite veritabanından okunabilmeli."""
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO events "
            "(title, category, status, capacity, venue_id, organizer_id, "
            "start_time, end_time) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "DB Okuma Testi",
                "Eğitim",
                "draft",
                50,
                1,
                1,
                "2026-12-15T10:00",
                "2026-12-15T12:00",
            ),
        )
        db.commit()

        event = db.execute("SELECT * FROM events WHERE title = ?", ("DB Okuma Testi",)).fetchone()

        assert event is not None
        assert event["status"] == "draft"
        assert event["capacity"] == 50
        assert event["category"] == "Eğitim"
