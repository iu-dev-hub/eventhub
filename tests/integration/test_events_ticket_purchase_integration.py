"""Events -> Tickets Bilet Al bağlantısı, BR-3.3 satış kapanışı ve veri güvenliği testleri."""

from datetime import datetime, timedelta, timezone

import pytest
from werkzeug.routing import BuildError

from app.core.db import get_db
from app.events import services

HTML_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
ISTANBUL_TZ = timezone(timedelta(hours=3))


def _iso(delta_minutes: int) -> str:
    return (datetime.now(ISTANBUL_TZ) + timedelta(minutes=delta_minutes)).strftime(
        "%Y-%m-%dT%H:%M"
    )


@pytest.fixture
def purchase_app(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) VALUES "
            "(1, 'org_buy@example.com', 'x', 'organizer', 1), "
            "(2, 'part_buy@example.com', 'x', 'participant', 0)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Bilet Test Salonu', 'Beyazıt', 100)"
        )
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES "
            "(10, 'Açık Etkinlik', 'Eğitim', 1, ?, ?, 5, 100, 'published', 1), "
            "(11, 'Yakın Satış Kapalı', 'Eğitim', 1, ?, ?, 10, 50, 'published', 1), "
            "(13, 'Taslak Etkinlik', 'Eğitim', 1, ?, ?, 10, 50, 'draft', 1), "
            "(14, 'İptal Etkinlik', 'Konser', 1, ?, ?, 10, 50, 'cancelled', 1)",
            (
                _iso(240),
                _iso(360),
                _iso(30),
                _iso(150),
                _iso(300),
                _iso(420),
                _iso(300),
                _iso(420),
            ),
        )
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, created_at) VALUES "
            "(1, 10, 2, 'paid', '2026-12-15T10:00:00'), "
            "(2, 10, 2, 'reserved', '2026-12-15T10:05:00')"
        )
        db.commit()
    return app


def test_published_eligible_event_links_to_tickets_and_hides_unverified_remaining_quota(
    purchase_app, client
):
    """Yayınlanmış uygun etkinlik /tickets/?event_id=<id> linkini verir; kesin olmayan kalan
    kontenjan gösterilmez ve toplam kapasite korunur (Bölüm 6.3)."""
    res = client.get("/events/10", headers=HTML_HEADERS)
    html = res.get_data(as_text=True)

    assert res.status_code == 200
    assert 'href="/tickets/?event_id=10"' in html
    assert "Bilet Al" in html
    assert "5 Kişi" in html
    assert "Kalan Kontenjan" not in html

    # Bağlantı hedefi 200 OK döner (kırık 404 /tickets/select/10 değil)
    tickets_res = client.get("/tickets/?event_id=10", headers=HTML_HEADERS)
    assert tickets_res.status_code == 200

    # Events görüntüleme hiçbir bilet kaydını değiştirmez
    with purchase_app.app_context():
        count = get_db().execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    assert count == 2


def test_sales_closed_within_one_hour_hides_buy_button_and_shows_notice(purchase_app, client):
    res = client.get("/events/11", headers=HTML_HEADERS)
    html = res.get_data(as_text=True)

    assert res.status_code == 200
    assert "Bilet Al" not in html
    assert "/tickets/?event_id=11" not in html
    assert "1 saat önce kapanmıştır" in html


@pytest.mark.parametrize(
    ("minutes_until_start", "expected_can_buy", "expected_closed"),
    [
        (59, False, True),
        (60, True, False),
        (61, True, False),
    ],
)
def test_sales_window_boundary_values_with_fixed_clock(
    purchase_app, minutes_until_start, expected_can_buy, expected_closed
):
    """BR-3.3 sınır değerleri sabit sistem saatiyle (59/60/61 dk) test edilir."""
    fixed_now = datetime(2026, 12, 20, 10, 0, tzinfo=ISTANBUL_TZ)
    start_str = (fixed_now + timedelta(minutes=minutes_until_start)).strftime("%Y-%m-%dT%H:%M")
    event = {"id": 10, "status": "published", "start_time": start_str}

    with purchase_app.app_context():
        state = services.get_event_ticket_purchase_state(get_db(), event, now=fixed_now)

    assert state["can_buy"] is expected_can_buy
    assert state["sales_closed"] is expected_closed
    assert state["remaining_capacity"] is None
    assert state["quota_verified"] is False


def test_draft_and_cancelled_events_never_show_buy_ticket_or_quota(purchase_app, client):
    with client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["user_role"] = "organizer"
        sess["user_email"] = "org_buy@example.com"

    for eid in (13, 14):
        res = client.get(f"/events/{eid}", headers=HTML_HEADERS)
        html = res.get_data(as_text=True)
        assert res.status_code == 200
        assert "Bilet Al" not in html
        assert "/tickets/?event_id=" not in html
        assert "Kalan Kontenjan" not in html


def test_missing_tickets_endpoint_does_not_render_broken_link(purchase_app, client, monkeypatch):
    import app.events.routes as events_routes

    real_url_for = events_routes.url_for

    def fake_url_for(endpoint, **values):
        if endpoint == "tickets.index":
            raise BuildError(endpoint, values, "GET")
        return real_url_for(endpoint, **values)

    monkeypatch.setattr(events_routes, "url_for", fake_url_for)

    res = client.get("/events/10", headers=HTML_HEADERS)
    html = res.get_data(as_text=True)

    assert res.status_code == 200
    assert "Bilet Al" not in html
    assert "şu anda kullanılamıyor" in html
