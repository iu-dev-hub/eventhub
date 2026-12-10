"""BR-2.6: Etkinlik listesinde arama/filtreleme ve gizlilik entegrasyon testleri."""

import pytest

from app.core.db import get_db


@pytest.fixture
def seeded_search(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Test Salonu', 'Örnek Adres', 100)"
        )
        db.executemany(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, 'hash', ?, ?)",
            [
                (10, "org10@example.com", "organizer", 1),
                (11, "org11@example.com", "organizer", 1),
                (20, "participant@example.com", "participant", 0),
                (30, "admin@example.com", "admin", 0),
            ],
        )
        db.executemany(
            "INSERT INTO events "
            "(id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (?, ?, ?, 1, ?, ?, 50, 0, ?, ?)",
            [
                (101, "İstanbul Yazılım Zirvesi", "Eğitim", "2026-12-15T10:00",
                 "2026-12-15T12:00", "published", 10),
                (102, "Iğdır Müzik Gecesi", "Konser", "2026-12-16T10:00",
                 "2026-12-16T12:00", "published", 11),
                (103, "Python Atölyesi", "Eğitim", "2026-12-15T13:00",
                 "2026-12-15T14:00", "draft", 10),
                (104, "Gizli Konferans", "Özel", "2026-12-17T10:00",
                 "2026-12-17T11:00", "draft", 11),
            ],
        )
        db.commit()
    return app


def _login(client, user_id, role):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["user_email"] = f"u{user_id}@example.com"
        sess["user_role"] = role


def test_guest_sees_search_controls_and_only_published(seeded_search, client):
    resp = client.get("/events/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'name="q"' in html
    assert 'name="category"' in html
    assert 'name="date"' in html
    assert "İstanbul Yazılım Zirvesi" in html
    assert "Iğdır Müzik Gecesi" in html
    assert "Python Atölyesi" not in html
    assert "Gizli Konferans" not in html
    assert '<option value="Özel"' not in html


def test_guest_search_combines_filters(seeded_search, client):
    resp = client.get(
        "/events/",
        query_string={"q": "istanbul", "category": "EĞİTİM", "date": "2026-12-15"},
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "İstanbul Yazılım Zirvesi" in html
    assert "Iğdır Müzik Gecesi" not in html
    assert "Python Atölyesi" not in html
    assert 'value="istanbul"' in html
    assert 'value="2026-12-15"' in html


def test_guest_empty_search_result_is_user_friendly(seeded_search, client):
    html = client.get("/events/", query_string={"q": "Bulunmayan"}).get_data(as_text=True)
    assert "Arama kriterlerine uygun etkinlik bulunamadı." in html
    assert "İstanbul Yazılım Zirvesi" not in html


def test_guest_search_cannot_find_draft_by_title(seeded_search, client):
    html = client.get("/events/", query_string={"q": "Python"}).get_data(as_text=True)
    assert "Python Atölyesi" not in html
    assert "Arama kriterlerine uygun etkinlik bulunamadı." in html


def test_owner_can_search_own_draft_but_not_other_owner_draft(seeded_search, client):
    _login(client, 10, "organizer")
    html = client.get("/events/", query_string={"q": "Python"}).get_data(as_text=True)
    assert "Python Atölyesi" in html
    html = client.get("/events/", query_string={"q": "Gizli"}).get_data(as_text=True)
    assert "Gizli Konferans" not in html
    assert "Arama kriterlerine uygun etkinlik bulunamadı." in html


def test_admin_can_find_drafts(seeded_search, client):
    _login(client, 30, "admin")
    html = client.get("/events/", query_string={"q": "Gizli"}).get_data(as_text=True)
    assert "Gizli Konferans" in html


def test_participant_can_only_find_published(seeded_search, client):
    _login(client, 20, "participant")
    html = client.get("/events/", query_string={"category": "Özel"}).get_data(as_text=True)
    assert "Gizli Konferans" not in html
    assert "Arama kriterlerine uygun etkinlik bulunamadı." in html


def test_turkish_characters_and_empty_date_protected(seeded_search, client):
    html = client.get("/events/", query_string={"q": "IĞDIR"}).get_data(as_text=True)
    assert "Iğdır Müzik Gecesi" in html
    html = client.get("/events/", query_string={"date": "bogus"}).get_data(as_text=True)
    assert "Arama kriterlerine uygun etkinlik bulunamadı." in html
