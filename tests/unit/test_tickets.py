from datetime import datetime, timedelta, timezone

import pytest

from app.core.db import get_db
from app.tickets import services


def _seed_event(db, event_id):
    """tickets.event_id -> events.id FK'si için gerçek bir (yayımlanmış) etkinlik ekler."""
    db.execute(
        "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
        "VALUES (1, 'Salon A', 'Adres', 100)"
    )
    db.execute(
        "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
        "VALUES (1, 'org@example.com', 'x', 'organizer')"
    )
    db.execute(
        "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) "
        "VALUES (?, 'Test', 'Eğitim', 1, '2027-12-01T10:00', '2027-12-01T12:00', 50, 0, "
        "'published', 1)",
        (event_id,),
    )
    db.commit()


def test_cancelled_tickets_do_not_use_capacity(app, monkeypatch):
    """İptal edilen biletlerin aktif kontenjandan sayılmadığını doğrular."""
    with app.app_context():
        db = get_db()
        _seed_event(db, 1)

        monkeypatch.setattr(services, "get_remaining_capacity", lambda event_id: 48)

        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, created_at) VALUES (?, ?, ?, ?)",
            (1, 1, "paid", "2026-03-02"),
        )
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, created_at) VALUES (?, ?, ?, ?)",
            (1, 2, "paid", "2026-03-02"),
        )
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, created_at) VALUES (?, ?, ?, ?)",
            (1, 3, "cancelled", "2026-03-02"),
        )
        db.commit()

        # Sadece paid olanlar sayılmalı (Beklenen: 2)
        assert services.count_active_tickets(event_id=1) == 2


def test_ticket_purchase_and_cancellation_capacity_flow(app, monkeypatch):
    """Bilet alındığında kontenjanın azaldığını, iptal edildiğinde arttığını doğrular."""
    with app.app_context():
        _seed_event(get_db(), 10)
        # Etkinlik kapasitesini 5 kabul edelim ve dinamik hesaplayalım
        fake_capacity = 5
        monkeypatch.setattr(
            services,
            "get_remaining_capacity",
            lambda eid: max(0, fake_capacity - services.count_active_tickets(eid)),
        )

        # 1. Bilet alımı öncesi kontrol
        initial_active = services.count_active_tickets(event_id=10)

        # 2. Bilet satın alma (Aktif bilet sayısı 1 artmalı)
        ticket_id = services.purchase_ticket(event_id=10, user_id=1)
        assert services.count_active_tickets(event_id=10) == initial_active + 1

        # 3. Bilet iptali (Aktif bilet sayısı 1 azalmalı, kontenjan eski haline dönmeli)
        services.cancel_ticket(ticket_id)
        assert services.count_active_tickets(event_id=10) == initial_active


def test_user_cannot_buy_more_than_2_tickets_for_same_event(app):
    """BR-3.1: Kullanıcı aynı etkinlik için 2'den fazla bilet alamaz (1, 2, 3 sınır testi)."""
    with app.app_context():
        db = get_db()
        _seed_event(db, 20)

        # 1. ve 2. bilet alınabilmeli
        t1 = services.purchase_ticket(event_id=20, user_id=5)
        t2 = services.purchase_ticket(event_id=20, user_id=5)
        assert t1 > 0
        assert t2 > t1

        # 3. bilet engellenmeli
        with pytest.raises(ValueError) as exc:
            services.purchase_ticket(event_id=20, user_id=5)
        assert "limit" in str(exc.value).lower() or "2" in str(exc.value)


def test_different_users_can_buy_up_to_limit(app):
    """Farklı kullanıcılar birbirinin limitinden etkilenmemeli."""
    with app.app_context():
        db = get_db()
        _seed_event(db, 21)

        services.purchase_ticket(event_id=21, user_id=10)
        services.purchase_ticket(event_id=21, user_id=11)  # hata olmamalı


def test_expired_reservation_is_cancelled(app):
    """US #211: 15 dakikadan eski reserved biletler iptal edilmeli."""
    with app.app_context():
        db = get_db()
        _seed_event(db, 30)

        old_time = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, created_at) VALUES (?, ?, ?, ?)",
            (30, 1, "reserved", old_time),
        )
        db.commit()

        cancelled_count = services.cancel_expired_reservations()
        assert cancelled_count == 1

        row = db.execute("SELECT status FROM tickets WHERE event_id = 30").fetchone()
        assert row["status"] == "cancelled"


def test_cannot_join_waitlist_twice(app, monkeypatch):
    with app.app_context():
        # Kontenjan dolu simüle et
        monkeypatch.setattr(services, "get_remaining_capacity", lambda eid: 0)
        monkeypatch.setattr(services, "is_user_on_waitlist", lambda uid, eid: False)

        # İlk katılım başarılı olmalı (gerçek DB yerine mock ile)
        # Not: Gerçek test için waitlist tablosu gerekir
        pass  # Şimdilik iskelet


def test_sales_closed_one_hour_before_event(app):
    """BR-3.3: Etkinlik başlangıcına 1 saatten az kaldıysa satış engellenmeli."""
    with app.app_context():
        db = get_db()
        # 30 dakika sonra başlayacak etkinlik ekle
        soon = (datetime.now(timezone.utc) + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
        db.execute(
            "INSERT OR IGNORE INTO venues (id, name, address, capacity) "
            "VALUES (99, 'Test', 'Addr', 100)"
        )
        db.execute(
            "INSERT OR IGNORE INTO users (id, email, password_hash, role) "
            "VALUES (99, 't@test.com', 'x', 'organizer')"        )
        db.execute(
            """
            INSERT INTO events (id, title, category, venue_id, start_time, end_time,
                                capacity, price, status, organizer_id)
            VALUES (99, 'Soon', 'Test', 99, ?, ?, 50, 0, 'published', 99)
            """,
            (soon, soon),
        )
        db.commit()

        with pytest.raises(ValueError) as exc:
            services.validate_sales_open(99)
        assert "1 saat" in str(exc.value) or "kapanmıştır" in str(exc.value)


def test_validate_and_use_ticket_success_and_reuse(app):
    with app.app_context():
        db = get_db()
        _seed_event(db, 50)
        # paid bilet oluştur
        db.execute(
            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
            "VALUES (50, 1, 'paid', 'TEST-QR-123', datetime('now'))"
        )
        db.commit()

        # İlk kullanım başarılı
        result = services.validate_and_use_ticket("TEST-QR-123")
        assert result["status"] == "used"

        # İkinci kullanım engellenmeli
        with pytest.raises(ValueError) as exc:
            services.validate_and_use_ticket("TEST-QR-123")
        assert "kullanılmış" in str(exc.value).lower()

