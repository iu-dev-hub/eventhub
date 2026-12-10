from datetime import datetime, timedelta, timezone

import pytest

from app.core.db import get_db
from app.tickets import services


def _seed_event(db, *, event_id: int, capacity: int, starts_delta: timedelta) -> str:
    """Test icin salon, organizator ve etkinlik kaydi olusturur."""
    now = datetime.now(timezone.utc)
    start_time = (now + starts_delta).strftime("%Y-%m-%d %H:%M:%S")
    end_time = (now + starts_delta + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
        "VALUES (901, 'Entegrasyon Salon', 'Test Cad. 1', 200)"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (901, 'org-int@example.com', 'hash', 'organizer')"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (902, 'user-int-1@example.com', 'hash', 'student')"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (903, 'user-int-2@example.com', 'hash', 'student')"
    )
    db.execute(
        "INSERT INTO events "
        "(id, title, category, venue_id, start_time, end_time, capacity, "
        "price, status, organizer_id) "
        "VALUES (?, ?, 'Seminer', 901, ?, ?, ?, 50.0, 'published', 901)",
        (event_id, f"Etkinlik {event_id}", start_time, end_time, capacity),
    )
    db.commit()
    return start_time


def test_reservation_quota_and_waitlist_flow(app, client):
    """Kontenjan dusumu, dolulukta bekleme listesi ve mukerrer kayit engeli."""
    with app.app_context():
        db = get_db()
        _seed_event(db, event_id=501, capacity=1, starts_delta=timedelta(hours=5))
        db.execute(
            "CREATE TABLE IF NOT EXISTS waitlist ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "user_id INTEGER NOT NULL, "
            "event_id INTEGER NOT NULL, "
            "created_at TEXT DEFAULT CURRENT_TIMESTAMP, "
            "UNIQUE(user_id, event_id))"
        )
        db.commit()

    res_purchase = client.post(
        "/tickets/purchase",
        data={"event_id": 501, "user_id": 902},
        follow_redirects=True,
    )
    assert res_purchase.status_code == 200

    with app.app_context():
        assert services.get_remaining_capacity(501) == 0

    res_wait_1 = client.post(
        "/tickets/waitlist",
        json={"event_id": 501, "user_id": 903},
    )
    assert res_wait_1.status_code == 201

    res_wait_dup = client.post(
        "/tickets/waitlist",
        json={"event_id": 501, "user_id": 903},
    )
    assert res_wait_dup.status_code == 409

    with app.app_context():
        db = get_db()
        active_count = db.execute(
            "SELECT COUNT(*) AS cnt FROM tickets "
            "WHERE event_id = 501 AND status IN ('reserved', 'paid')"
        ).fetchone()["cnt"]
        waitlist_count = db.execute(
            "SELECT COUNT(*) AS cnt FROM waitlist WHERE event_id = 501 AND user_id = 903"
        ).fetchone()["cnt"]
        assert active_count == 1
        assert waitlist_count == 1


def test_sales_closed_within_one_hour_and_past_event(app, client):
    """BR-3.3: Etkinlige 1 saatten az kala veya gecmis saatte satis kapanir."""
    with app.app_context():
        db = get_db()
        _seed_event(db, event_id=502, capacity=10, starts_delta=timedelta(minutes=30))
        _seed_event(db, event_id=503, capacity=10, starts_delta=timedelta(hours=-2))

    res_soon = client.post(
        "/tickets/purchase",
        data={"event_id": 502, "user_id": 902},
        follow_redirects=True,
    )
    assert res_soon.status_code == 200
    body_soon = res_soon.get_data(as_text=True).lower()
    assert "1 saat" in body_soon or "kapan" in body_soon

    res_past = client.post(
        "/tickets/purchase",
        data={"event_id": 503, "user_id": 902},
        follow_redirects=True,
    )
    assert res_past.status_code == 200

    with app.app_context():
        db = get_db()
        count_502 = db.execute(
            "SELECT COUNT(*) AS cnt FROM tickets WHERE event_id = 502"
        ).fetchone()["cnt"]
        count_503 = db.execute(
            "SELECT COUNT(*) AS cnt FROM tickets WHERE event_id = 503"
        ).fetchone()["cnt"]
        assert count_502 == 0
        assert count_503 == 0


def test_qr_checkin_and_duplicate_use_blocked(app):
    """BR-3.6 / BR-3.7: Odenmis QR bilet girise alinir, ikinci kullanim engellenir."""
    with app.app_context():
        db = get_db()
        _seed_event(db, event_id=504, capacity=20, starts_delta=timedelta(hours=2))
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, qr_code, created_at) "
            "VALUES (7701, 504, 902, 'paid', 'QR-EVENTHUB-7701', ?)",
            (now_str,),
        )
        db.commit()

        result = services.validate_and_use_ticket("QR-EVENTHUB-7701")
        assert result["ticket_id"] == 7701
        assert result["status"] == "used"

        with pytest.raises(ValueError):
            services.validate_and_use_ticket("QR-EVENTHUB-7701")
