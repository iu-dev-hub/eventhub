"""QA bulgulari: iptal rozeti, yayinla yetkisi, fiyat ve HTML erisim hatasi."""

import pytest

from app.core.db import get_db


@pytest.fixture
def qa_event_data(app):
    with app.app_context():
        db = get_db()
        db.executemany(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, 'qa-hash', ?, ?)",
            [
                (6101, "qa-approved-6101@example.com", "organizer", 1),
                (6102, "qa-revoked-6102@example.com", "organizer", 0),
                (6103, "qa-admin-6103@example.com", "admin", 0),
                (6104, "qa-participant-6104@example.com", "participant", 0),
            ],
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (6101, 'QA Hall', 'QA Address', 100)"
        )
        for event_id, status, price, owner_id in [
            (6101, "draft", 0, 6101),
            (6102, "draft", 99.5, 6102),
            (6103, "published", 150, 6101),
            (6104, "cancelled", 99.5, 6101),
        ]:
            db.execute(
                "INSERT INTO events (id, title, category, venue_id, start_time, "
                "end_time, capacity, price, status, organizer_id) "
                "VALUES (?, 'QA Demo Event', 'Education', 6101, "
                "'2027-01-20T10:00', '2027-01-20T12:00', 50, ?, ?, ?)",
                (event_id, price, status, owner_id),
            )
        # Verify decimal formatting on a distinct published event.
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, "
            "end_time, capacity, price, status, organizer_id) "
            "VALUES (6105, 'QA Published Decimal Event', 'Education', 6101, "
            "'2027-02-20T10:00', '2027-02-20T12:00', 50, 99.5, 'published', 6101)"
        )
        db.commit()


def _login(client, user_id=None, role=None):
    with client.session_transaction() as session:
        session.clear()
        if user_id is not None:
            session["user_id"] = user_id
            session["user_role"] = role


def _get_html(client, url):
    return client.get(url, headers={"Accept": "text/html"})


def test_cancelled_badge_in_list_and_detail(qa_event_data, client):
    _login(client, 6101, "organizer")
    for url in ("/events/", "/events/6104"):
        response = _get_html(client, url)
        assert response.status_code == 200
        assert "İptal Edildi" in response.get_data(as_text=True)
        assert "status-cancelled" in response.get_data(as_text=True)


@pytest.mark.parametrize("url", ["/events/", "/events/6102"])
def test_revoked_organizer_no_publish_button(qa_event_data, client, url):
    _login(client, 6102, "organizer")
    response = _get_html(client, url)
    assert response.status_code == 200
    assert 'class="btn btn-publish"' not in response.get_data(as_text=True)


@pytest.mark.parametrize("url", ["/events/", "/events/6101"])
def test_approved_owner_publish_button(qa_event_data, client, url):
    _login(client, 6101, "organizer")
    response = _get_html(client, url)
    assert response.status_code == 200
    assert 'class="btn btn-publish"' in response.get_data(as_text=True)


def test_integer_and_decimal_price_in_list(qa_event_data, client):
    response = _get_html(client, "/events/")
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    assert "150 TL" in text
    assert "150.0 TL" not in text
    # Decimal price must also display correctly for public published events.
    assert "QA Published Decimal Event" in text
    assert "99.50 TL" in text
    detail = _get_html(client, "/events/6105")
    assert detail.status_code == 200
    assert "99.50 TL" in detail.get_data(as_text=True)
    _login(client, 6101, "organizer")
    text = _get_html(client, "/events/").get_data(as_text=True)
    assert "99.50 TL" in text


def test_create_price_accepts_cents(qa_event_data, client):
    _login(client, 6101, "organizer")
    response = _get_html(client, "/events/create")
    assert response.status_code == 200
    assert 'name="price" type="number" min="0" step="0.01"' in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "url,user_id,role,status",
    [
        ("/events/create", None, None, 401),
        ("/events/create", 6104, "participant", 403),
        ("/events/create", 6103, "admin", 403),
        ("/events/venues/create", None, None, 401),
        ("/events/venues/create", 6104, "participant", 403),
        ("/events/venues/create", 6101, "organizer", 403),
    ],
)
def test_direct_browser_forbidden_is_html(qa_event_data, client, url, user_id, role, status):
    _login(client, user_id, role)
    response = _get_html(client, url)
    assert response.status_code == status
    assert response.mimetype == "text/html"
    assert "erişim yetkiniz bulunmuyor" in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "url,user_id,role,status",
    [
        ("/events/create", None, None, 401),
        ("/events/create", 6104, "participant", 403),
        ("/events/venues/create", 6101, "organizer", 403),
    ],
)
def test_api_forbidden_stays_json(qa_event_data, client, url, user_id, role, status):
    _login(client, user_id, role)
    response = client.get(url, headers={"Accept": "application/json"})
    assert response.status_code == status
    assert response.is_json
    assert "error" in response.get_json()
