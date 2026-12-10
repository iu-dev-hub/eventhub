"""Team Events: etkinlik tarihleri arayüzde okunur, API'de ISO kalır."""

from app.core.db import get_db


def test_event_datetime_filter(app):
    with app.app_context():
        fmt = app.jinja_env.filters["event_datetime"]
        assert fmt("2026-12-15T10:00") == "15.12.2026 10:00"
        assert fmt("2026-12-15T12:30") == "15.12.2026 12:30"
        assert fmt("2026-12-15 10:00:00") == "15.12.2026 10:00"
        assert fmt(None) == "Belirtilmedi"
        assert fmt("gecersiz") == "gecersiz"


def test_event_list_and_detail_display_formatted_dates(app, client):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role) "
            "VALUES (123, 'date-test@example.com', 'hash', 'organizer')"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (123, 'Test Salonu', 'Test Adresi', 100)"
        )
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, "
            "end_time, capacity, price, status, organizer_id) "
            "VALUES (123, 'Tarih Test Etkinligi', 'Egitim', 123, ?, ?, "
            "50, 0, 'published', 123)",
            ("2026-12-15T10:00", "2026-12-15T12:30"),
        )
        db.commit()

    for url in ("/events/", "/events/123"):
        response = client.get(url, headers={"Accept": "text/html"})
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert "15.12.2026 10:00" in html
        assert "15.12.2026 12:30" in html
        assert 'datetime="2026-12-15T10:00"' in html
        assert 'datetime="2026-12-15T12:30"' in html

    response = client.get("/events/123", headers={"Accept": "application/json"})
    assert response.status_code == 200
    assert response.get_json()["start_time"] == "2026-12-15T10:00"
    assert response.get_json()["end_time"] == "2026-12-15T12:30"
