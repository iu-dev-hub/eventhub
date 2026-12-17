from concurrent.futures import ThreadPoolExecutor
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


def test_user_cannot_buy_more_than_4_tickets_for_same_event(app):
    """US #208: Kullanıcı aynı etkinlik için 4’ten fazla bilet alamaz."""
    with app.app_context():
        db = get_db()
        _seed_event(db, 20)

        # 4 bilet al
        for _ in range(4):
            services.purchase_ticket(event_id=20, user_id=5)

        # 5. bilet engellenmeli
        with pytest.raises(ValueError) as exc:
            services.purchase_ticket(event_id=20, user_id=5)
        assert "limit" in str(exc.value).lower() or "4" in str(exc.value)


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
            "VALUES (99, 't@test.com', 'x', 'organizer')"
        )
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


def _prepare_waitlist_offer_test(db):
    """BR-3.4 için geçici bekleme listesi tablosu oluşturur."""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS waitlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            event_id INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )


def test_get_next_waitlist_user_empty(app):
    """BR-3.4: Bekleme listesi boşsa None dönmelidir."""
    with app.app_context():
        db = get_db()
        _prepare_waitlist_offer_test(db)

        assert services.get_next_waitlist_user(701) is None


def test_get_next_waitlist_user_fifo(app):
    """BR-3.4: İlk katılan kullanıcı seçilmelidir."""
    with app.app_context():
        db = get_db()
        _prepare_waitlist_offer_test(db)

        db.executemany(
            """
            INSERT INTO waitlist (user_id, event_id, created_at)
            VALUES (?, ?, ?)
            """,
            [
                (904, 701, "2026-12-17 14:05:00"),
                (903, 701, "2026-12-17 14:00:00"),
                (905, 701, "2026-12-17 14:10:00"),
            ],
        )
        db.commit()

        assert services.get_next_waitlist_user(701) == 903


def test_get_next_waitlist_user_same_timestamp(app):
    """BR-3.4: Aynı zamanda katılanlarda kayıt sırası korunmalıdır."""
    with app.app_context():
        db = get_db()
        _prepare_waitlist_offer_test(db)

        db.executemany(
            """
            INSERT INTO waitlist (user_id, event_id, created_at)
            VALUES (?, ?, ?)
            """,
            [
                (903, 701, "2026-12-17 14:00:00"),
                (904, 701, "2026-12-17 14:00:00"),
            ],
        )
        db.commit()

        assert services.get_next_waitlist_user(701) == 903


def test_get_next_waitlist_user_event_isolation(app):
    """BR-3.4: Farklı etkinliklerin bekleme sıraları karışmamalıdır."""
    with app.app_context():
        db = get_db()
        _prepare_waitlist_offer_test(db)

        db.executemany(
            """
            INSERT INTO waitlist (user_id, event_id, created_at)
            VALUES (?, ?, ?)
            """,
            [
                (903, 702, "2026-12-17 14:00:00"),
                (904, 701, "2026-12-17 14:05:00"),
            ],
        )
        db.commit()

        assert services.get_next_waitlist_user(701) == 904
        assert services.get_next_waitlist_user(702) == 903


def _seed_waitlist_offer_event(db):
    """BR-3.4 teklif testleri için etkinlik ve kullanıcı oluşturur."""
    _seed_event(db, 701)

    db.execute(
        "UPDATE events SET capacity = 1 WHERE id = ?",
        (701,),
    )

    for user_id in (902, 903, 904):
        db.execute(
            """
            INSERT INTO users (id, email, password_hash, role)
            VALUES (?, ?, 'hash', 'user')
            """,
            (user_id, f"user{user_id}@test.com"),
        )

    db.commit()


def test_create_waitlist_offer_first_user(app):
    """BR-3.4: İlk sıradaki kullanıcıya teklif oluşturulur."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        db.executemany(
            """
            INSERT INTO waitlist (user_id, event_id, created_at)
            VALUES (?, ?, ?)
            """,
            [
                (903, 701, "2026-12-17 14:00:00"),
                (904, 701, "2026-12-17 14:05:00"),
            ],
        )
        db.commit()

        offer_id = services.create_waitlist_offer(701, 15)

        assert offer_id is not None

        offer = db.execute(
            "SELECT * FROM waitlist_offers WHERE id = ?",
            (offer_id,),
        ).fetchone()

        assert offer["user_id"] == 903
        assert offer["event_id"] == 701
        assert offer["status"] == "pending"

        created_at = datetime.fromisoformat(offer["created_at"])
        expires_at = datetime.fromisoformat(offer["expires_at"])

        assert expires_at - created_at == timedelta(minutes=15)


def test_create_waitlist_offer_empty_queue(app):
    """BR-3.4: Bekleyen kullanıcı yoksa teklif oluşturulmaz."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        assert services.create_waitlist_offer(701, 15) is None


def test_create_waitlist_offer_when_capacity_full(app):
    """BR-3.4: Kontenjan doluyken teklif oluşturulmaz."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        services.purchase_ticket(701, 902)
        services.join_waitlist(903, 701)

        assert services.create_waitlist_offer(701, 15) is None


def test_create_waitlist_offer_prevents_overbooking(app):
    """BR-3.4: Bir boş yer için iki aktif teklif oluşturulmaz."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        db.executemany(
            """
            INSERT INTO waitlist (user_id, event_id, created_at)
            VALUES (?, ?, ?)
            """,
            [
                (903, 701, "2026-12-17 14:00:00"),
                (904, 701, "2026-12-17 14:05:00"),
            ],
        )
        db.commit()

        first_offer = services.create_waitlist_offer(701, 15)
        second_offer = services.create_waitlist_offer(701, 15)

        assert first_offer is not None
        assert second_offer is None

        row = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM waitlist_offers
            WHERE event_id = ? AND status = 'pending'
            """,
            (701,),
        ).fetchone()

        assert row["total"] == 1


@pytest.mark.parametrize("duration", [0, -1])
def test_create_waitlist_offer_invalid_duration(app, duration):
    """BR-3.4: Geçersiz teklif süresi kabul edilmez."""
    with app.app_context():
        with pytest.raises(ValueError):
            services.create_waitlist_offer(701, duration)


def test_get_waitlist_offers_user_isolation(app):
    """BR-3.4: Kullanıcı yalnızca kendi tekliflerini görür."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        db.execute(
            """
            INSERT INTO waitlist (user_id, event_id)
            VALUES (?, ?)
            """,
            (903, 701),
        )

        offer_id = services.create_waitlist_offer(701, 15)
        db.commit()

        offers = services.get_waitlist_offers(903)

        assert len(offers) == 1
        assert offers[0]["id"] == offer_id
        assert services.get_waitlist_offers(904) == []


def test_get_waitlist_offers_excludes_expired(app):
    """BR-3.4: Süresi dolmuş teklifler listelenmez."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        db.execute(
            """
            INSERT INTO waitlist (user_id, event_id)
            VALUES (?, ?)
            """,
            (903, 701),
        )

        offer_id = services.create_waitlist_offer(701, 15)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        assert services.get_waitlist_offers(903) == []


def test_validate_waitlist_offer_wrong_user(app):
    """BR-3.4: Başka kullanıcıya ait teklif işlenemez."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        db.execute(
            """
            INSERT INTO waitlist (user_id, event_id)
            VALUES (?, ?)
            """,
            (903, 701),
        )

        offer_id = services.create_waitlist_offer(701, 15)
        db.commit()

        with pytest.raises(ValueError, match="Teklif bulunamadı"):
            services._validate_waitlist_offer(offer_id, 904)


def test_validate_waitlist_offer_expired(app):
    """BR-3.4: Süresi dolmuş teklif işlenemez."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        db.execute(
            """
            INSERT INTO waitlist (user_id, event_id)
            VALUES (?, ?)
            """,
            (903, 701),
        )

        offer_id = services.create_waitlist_offer(701, 15)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        with pytest.raises(ValueError, match="süresi dolmuş"):
            services._validate_waitlist_offer(offer_id, 903)


@pytest.mark.parametrize("status", ["accepted", "declined", "expired"])
def test_validate_waitlist_offer_inactive(app, status):
    """BR-3.4: Yanıtlanmış teklif tekrar işlenemez."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        db.execute(
            """
            INSERT INTO waitlist (user_id, event_id)
            VALUES (?, ?)
            """,
            (903, 701),
        )

        offer_id = services.create_waitlist_offer(701, 15)

        db.execute(
            "UPDATE waitlist_offers SET status = ? WHERE id = ?",
            (status, offer_id),
        )
        db.commit()

        with pytest.raises(ValueError, match="artık aktif değil"):
            services._validate_waitlist_offer(offer_id, 903)


def _prepare_decline_offer_test(db):
    """BR-3.4: Ret işlemi için bekleme listesi hazırlar."""
    _seed_waitlist_offer_event(db)

    db.executemany(
        """
        INSERT INTO waitlist (user_id, event_id, created_at)
        VALUES (?, ?, ?)
        """,
        [
            (903, 701, "2026-12-17 14:00:00"),
            (904, 701, "2026-12-17 14:05:00"),
            (902, 701, "2026-12-17 14:10:00"),
        ],
    )

    offer_id = services.create_waitlist_offer(701, 15)
    db.commit()

    return offer_id


def test_decline_waitlist_offer_passes_to_next_user(app):
    """BR-3.4: Reddedilen teklif sıradaki kullanıcıya devredilir."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        next_offer_id = services.decline_waitlist_offer(offer_id, 903, 15)

        old_offer = db.execute(
            "SELECT * FROM waitlist_offers WHERE id = ?",
            (offer_id,),
        ).fetchone()

        next_offer = db.execute(
            "SELECT * FROM waitlist_offers WHERE id = ?",
            (next_offer_id,),
        ).fetchone()

        assert old_offer["status"] == "declined"
        assert old_offer["responded_at"] is not None
        assert next_offer["user_id"] == 904
        assert next_offer["status"] == "pending"
        assert not services.is_user_on_waitlist(903, 701)


def test_decline_waitlist_offer_empty_queue(app):
    """BR-3.4: Başka kullanıcı yoksa yeni teklif oluşturulmaz."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            DELETE FROM waitlist
            WHERE event_id = ? AND user_id != ?
            """,
            (701, 903),
        )
        db.commit()

        result = services.decline_waitlist_offer(offer_id, 903, 15)

        assert result is None
        assert not services.is_user_on_waitlist(903, 701)
        assert services.get_waitlist_offers(903) == []


def test_decline_waitlist_offer_wrong_user(app):
    """BR-3.4: Başka kullanıcının teklifi reddedilemez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        with pytest.raises(ValueError, match="Teklif bulunamadı"):
            services.decline_waitlist_offer(offer_id, 904, 15)

        offers = services.get_waitlist_offers(903)

        assert len(offers) == 1
        assert offers[0]["status"] == "pending"


def test_decline_waitlist_offer_twice(app):
    """BR-3.4: Aynı teklif iki kez reddedilemez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        services.decline_waitlist_offer(offer_id, 903, 15)

        with pytest.raises(ValueError, match="artık aktif değil"):
            services.decline_waitlist_offer(offer_id, 903, 15)

        assert len(services.get_waitlist_offers(904)) == 1
        assert services.get_waitlist_offers(902) == []


def test_decline_waitlist_offer_rollback(app, monkeypatch):
    """BR-3.4: Devir başarısız olursa ret işlemi geri alınır."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        def fail_offer_creation(*args):
            raise RuntimeError("Teklif oluşturma hatası.")

        monkeypatch.setattr(
            services,
            "create_waitlist_offer",
            fail_offer_creation,
        )

        with pytest.raises(RuntimeError):
            services.decline_waitlist_offer(offer_id, 903, 15)

        offers = services.get_waitlist_offers(903)

        assert len(offers) == 1
        assert offers[0]["status"] == "pending"
        assert services.is_user_on_waitlist(903, 701)
        assert services.get_waitlist_offers(904) == []


def test_expire_waitlist_offers_passes_to_next_user(app):
    """BR-3.4: Süresi dolan teklif sıradaki kullanıcıya devredilir."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        result = services.expire_waitlist_offers(15)

        old_offer = db.execute(
            "SELECT * FROM waitlist_offers WHERE id = ?",
            (offer_id,),
        ).fetchone()

        next_offers = services.get_waitlist_offers(904)

        assert result == 1
        assert old_offer["status"] == "expired"
        assert old_offer["responded_at"] is not None
        assert not services.is_user_on_waitlist(903, 701)
        assert len(next_offers) == 1
        assert next_offers[0]["status"] == "pending"


def test_expire_waitlist_offers_keeps_active_offer(app):
    """BR-3.4: Süresi dolmamış teklif korunur."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        result = services.expire_waitlist_offers(15)

        offers = services.get_waitlist_offers(903)

        assert result == 0
        assert len(offers) == 1
        assert offers[0]["id"] == offer_id
        assert offers[0]["status"] == "pending"
        assert services.get_waitlist_offers(904) == []


def test_expire_waitlist_offers_empty_queue(app):
    """BR-3.4: Sırada kullanıcı yoksa yeni teklif oluşturulmaz."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            DELETE FROM waitlist
            WHERE event_id = ? AND user_id != ?
            """,
            (701, 903),
        )

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        result = services.expire_waitlist_offers(15)

        pending_count = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM waitlist_offers
            WHERE event_id = ? AND status = 'pending'
            """,
            (701,),
        ).fetchone()["total"]

        assert result == 1
        assert pending_count == 0
        assert not services.is_user_on_waitlist(903, 701)


def test_expire_waitlist_offers_twice(app):
    """BR-3.4: Süresi dolan teklif ikinci kez işlenmez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        assert services.expire_waitlist_offers(15) == 1
        assert services.expire_waitlist_offers(15) == 0

        assert len(services.get_waitlist_offers(904)) == 1
        assert services.get_waitlist_offers(902) == []


def test_expire_waitlist_offers_rollback(app, monkeypatch):
    """BR-3.4: Devir hatasında zaman aşımı işlemi geri alınır."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        def fail_offer_creation(*args):
            raise RuntimeError("Teklif oluşturma hatası.")

        monkeypatch.setattr(
            services,
            "create_waitlist_offer",
            fail_offer_creation,
        )

        with pytest.raises(RuntimeError):
            services.expire_waitlist_offers(15)

        offer = db.execute(
            "SELECT * FROM waitlist_offers WHERE id = ?",
            (offer_id,),
        ).fetchone()

        assert offer["status"] == "pending"
        assert offer["responded_at"] is None
        assert services.is_user_on_waitlist(903, 701)
        assert services.get_waitlist_offers(904) == []


@pytest.mark.parametrize("duration", [0, -1])
def test_expire_waitlist_offers_invalid_duration(app, duration):
    """BR-3.4: Geçersiz teklif süresi kabul edilmez."""
    with app.app_context():
        with pytest.raises(ValueError):
            services.expire_waitlist_offers(duration)


def test_accept_waitlist_offer_creates_ticket(app):
    """BR-3.4: Kabul edilen teklif bilet kaydına dönüştürülür."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        ticket_id = services.accept_waitlist_offer(offer_id, 903)

        ticket = db.execute(
            "SELECT * FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()

        offer = db.execute(
            "SELECT * FROM waitlist_offers WHERE id = ?",
            (offer_id,),
        ).fetchone()

        assert ticket["user_id"] == 903
        assert ticket["event_id"] == 701
        assert ticket["status"] == "paid"
        assert offer["status"] == "accepted"
        assert offer["responded_at"] is not None
        assert not services.is_user_on_waitlist(903, 701)
        assert services.get_remaining_capacity(701) == 0
        assert services.get_waitlist_offers(904) == []
        assert services.is_user_on_waitlist(904, 701)


def test_accept_waitlist_offer_wrong_user(app):
    """BR-3.4: Başkasının teklifi kabul edilemez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        with pytest.raises(ValueError, match="Teklif bulunamadı"):
            services.accept_waitlist_offer(offer_id, 904)

        assert services.count_user_tickets_for_event(904, 701) == 0
        assert len(services.get_waitlist_offers(903)) == 1


def test_accept_waitlist_offer_twice(app):
    """BR-3.4: Aynı teklif iki kez kabul edilemez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        services.accept_waitlist_offer(offer_id, 903)

        with pytest.raises(ValueError, match="artık aktif değil"):
            services.accept_waitlist_offer(offer_id, 903)

        assert services.count_user_tickets_for_event(903, 701) == 1


def test_accept_waitlist_offer_expired(app):
    """BR-3.4: Süresi dolmuş teklif kabul edilemez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        with pytest.raises(ValueError, match="süresi dolmuş"):
            services.accept_waitlist_offer(offer_id, 903)

        assert services.count_user_tickets_for_event(903, 701) == 0


def test_accept_waitlist_offer_full_capacity(app):
    """BR-3.4: Dolu kontenjanda fazladan bilet oluşturulmaz."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            INSERT INTO tickets (
                event_id, user_id, status, created_at
            )
            VALUES (701, 902, 'paid', datetime('now'))
            """
        )
        db.commit()

        with pytest.raises(ValueError, match="kontenjanı dolu"):
            services.accept_waitlist_offer(offer_id, 903)

        assert services.count_user_tickets_for_event(903, 701) == 0
        assert len(services.get_waitlist_offers(903)) == 1


def test_accept_waitlist_offer_paid_event(app):
    """BR-3.4: Ücretli etkinlikte ödemesiz bilet oluşturulmaz."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            "UPDATE events SET price = 100 WHERE id = ?",
            (701,),
        )
        db.commit()

        with pytest.raises(ValueError, match="ödeme gereklidir"):
            services.accept_waitlist_offer(offer_id, 903)

        assert services.count_user_tickets_for_event(903, 701) == 0
        assert len(services.get_waitlist_offers(903)) == 1


def test_accept_waitlist_offer_cancelled_event(app):
    """BR-3.4: İptal edilmiş etkinliğin teklifi kabul edilemez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            "UPDATE events SET status = 'cancelled' WHERE id = ?",
            (701,),
        )
        db.commit()

        with pytest.raises(ValueError, match="satışına açık değil"):
            services.accept_waitlist_offer(offer_id, 903)

        assert services.count_user_tickets_for_event(903, 701) == 0


def _prepare_cancellation_offer_test(db):
    """BR-3.4: Dolu etkinlik ve bekleme listesi hazırlar."""
    _seed_waitlist_offer_event(db)

    ticket_id = services.purchase_ticket(701, 902)

    services.join_waitlist(903, 701)
    services.join_waitlist(904, 701)

    return ticket_id


def test_cancel_ticket_creates_waitlist_offer(app):
    """BR-3.4: Bilet iptalinde otomatik teklif oluşturulur."""
    with app.app_context():
        db = get_db()
        ticket_id = _prepare_cancellation_offer_test(db)

        services.cancel_ticket(ticket_id)

        ticket = db.execute(
            "SELECT status FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()

        offers = services.get_waitlist_offers(903)

        assert ticket["status"] == "cancelled"
        assert len(offers) == 1
        assert offers[0]["event_id"] == 701
        assert offers[0]["status"] == "pending"
        assert services.get_waitlist_offers(904) == []


def test_cancel_ticket_without_waitlist(app):
    """BR-3.4: Bekleme listesi boşsa teklif oluşturulmaz."""
    with app.app_context():
        db = get_db()
        _seed_waitlist_offer_event(db)

        ticket_id = services.purchase_ticket(701, 902)

        services.cancel_ticket(ticket_id)

        row = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM waitlist_offers
            WHERE event_id = ?
            """,
            (701,),
        ).fetchone()

        assert row["total"] == 0
        assert services.get_remaining_capacity(701) == 1


def test_cancel_ticket_does_not_create_duplicate_offer(app):
    """BR-3.4: Aynı bilet ikinci kez teklif oluşturamaz."""
    with app.app_context():
        db = get_db()
        ticket_id = _prepare_cancellation_offer_test(db)

        services.cancel_ticket(ticket_id)

        with pytest.raises(ValueError, match="zaten iptal"):
            services.cancel_ticket(ticket_id)

        assert len(services.get_waitlist_offers(903)) == 1
        assert services.get_waitlist_offers(904) == []


def test_cancel_ticket_waitlist_offer_rollback(app, monkeypatch):
    """BR-3.4: Teklif oluşturma hatasında bilet iptali geri alınır."""
    with app.app_context():
        db = get_db()
        ticket_id = _prepare_cancellation_offer_test(db)

        def fail_offer_creation(*args):
            raise RuntimeError("Teklif oluşturma hatası.")

        monkeypatch.setattr(
            services,
            "create_waitlist_offer",
            fail_offer_creation,
        )

        with pytest.raises(RuntimeError):
            services.cancel_ticket(ticket_id)

        ticket = db.execute(
            "SELECT status FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()

        assert ticket["status"] == "paid"
        assert services.is_user_on_waitlist(903, 701)
        assert services.get_waitlist_offers(903) == []
        assert services.get_remaining_capacity(701) == 0


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/tickets/offers"),
        ("POST", "/tickets/offers/1/accept"),
        ("POST", "/tickets/offers/1/decline"),
    ],
)
def test_waitlist_offer_api_requires_login(client, method, url):
    """BR-3.4: Oturum açmayan kullanıcı teklif işlemi yapamaz."""
    response = client.open(url, method=method)

    assert response.status_code == 401
    assert response.get_json()["error"] == "Oturum açılmamış."


def test_list_waitlist_offers_api(app, client):
    """BR-3.4: Kullanıcı yalnızca kendi tekliflerini görüntüler."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

    with client.session_transaction() as session:
        session["user_id"] = 903

    response = client.get("/tickets/offers")

    assert response.status_code == 200

    offers = response.get_json()["offers"]

    assert len(offers) == 1
    assert offers[0]["id"] == offer_id
    assert offers[0]["user_id"] == 903


def test_list_waitlist_offers_api_user_isolation(app, client):
    """BR-3.4: Başka kullanıcıya ait teklifler listelenmez."""
    with app.app_context():
        db = get_db()
        _prepare_decline_offer_test(db)

    with client.session_transaction() as session:
        session["user_id"] = 904

    response = client.get("/tickets/offers?user_id=903")

    assert response.status_code == 200
    assert response.get_json()["offers"] == []


def test_accept_waitlist_offer_api(app, client):
    """BR-3.4: Kullanıcı kendi teklifini API üzerinden kabul eder."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

    with client.session_transaction() as session:
        session["user_id"] = 903

    response = client.post(f"/tickets/offers/{offer_id}/accept")

    assert response.status_code == 200

    ticket_id = response.get_json()["ticket_id"]

    with app.app_context():
        ticket = (
            get_db()
            .execute(
                "SELECT user_id, event_id, status FROM tickets WHERE id = ?",
                (ticket_id,),
            )
            .fetchone()
        )

        assert ticket["user_id"] == 903
        assert ticket["event_id"] == 701
        assert ticket["status"] == "paid"


def test_decline_waitlist_offer_api(app, client):
    """BR-3.4: Reddedilen teklif sıradaki kullanıcıya devredilir."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

    with client.session_transaction() as session:
        session["user_id"] = 903

    response = client.post(f"/tickets/offers/{offer_id}/decline")

    assert response.status_code == 200

    with app.app_context():
        assert services.get_waitlist_offers(903) == []

        next_offers = services.get_waitlist_offers(904)

        assert len(next_offers) == 1
        assert next_offers[0]["status"] == "pending"


@pytest.mark.parametrize("action", ["accept", "decline"])
def test_waitlist_offer_api_rejects_wrong_user(app, client, action):
    """BR-3.4: Kullanıcı başkasının teklifini kabul veya reddedemez."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

    with client.session_transaction() as session:
        session["user_id"] = 904

    response = client.post(
        f"/tickets/offers/{offer_id}/{action}",
        json={"user_id": 903},
    )

    assert response.status_code == 409

    with app.app_context():
        offers = services.get_waitlist_offers(903)

        assert len(offers) == 1
        assert offers[0]["id"] == offer_id
        assert offers[0]["status"] == "pending"


def test_waitlist_offer_api_processes_expired_offer(app, client):
    """BR-3.4: Süresi dolan teklif API isteğinde sıradaki kişiye geçer."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

    with client.session_transaction() as session:
        session["user_id"] = 904

    response = client.get("/tickets/offers")

    assert response.status_code == 200

    offers = response.get_json()["offers"]

    assert len(offers) == 1
    assert offers[0]["user_id"] == 904
    assert offers[0]["status"] == "pending"
    assert offers[0]["id"] != offer_id

    with app.app_context():
        old_offer = (
            get_db()
            .execute(
                "SELECT status FROM waitlist_offers WHERE id = ?",
                (offer_id,),
            )
            .fetchone()
        )

        assert old_offer["status"] == "expired"
        assert not services.is_user_on_waitlist(903, 701)


def test_available_capacity_excludes_pending_offer(app):
    """BR-3.4: Bekleyen teklif normal satış kontenjanından düşülür."""
    with app.app_context():
        db = get_db()
        _prepare_decline_offer_test(db)

        assert services.get_remaining_capacity(701) == 1
        assert services.count_pending_waitlist_offers(701) == 1
        assert services.get_available_capacity(701) == 0


@pytest.mark.parametrize(
    "operation",
    [
        services.purchase_ticket,
        services.reserve_ticket,
    ],
)
def test_pending_offer_blocks_normal_booking(app, operation):
    """BR-3.4: Teklife ayrılan yer başka kullanıcıya verilmez."""
    with app.app_context():
        db = get_db()
        _prepare_decline_offer_test(db)

        with pytest.raises(ValueError, match="Kontenjan dolu"):
            operation(701, 902)

        assert services.count_active_tickets(701) == 0
        assert services.count_pending_waitlist_offers(701) == 1
        assert services.get_available_capacity(701) == 0


@pytest.mark.parametrize(
    "operation",
    [
        services.purchase_ticket,
        services.reserve_ticket,
    ],
)
def test_booking_with_unallocated_capacity(app, operation):
    """BR-3.4: Teklife ayrılmamış kontenjan kullanılabilir."""
    with app.app_context():
        db = get_db()
        _prepare_decline_offer_test(db)

        db.execute(
            "UPDATE events SET capacity = 2 WHERE id = ?",
            (701,),
        )
        db.commit()

        ticket_id = operation(701, 902)

        assert ticket_id > 0
        assert services.get_remaining_capacity(701) == 1
        assert services.get_available_capacity(701) == 0


def test_offer_owner_can_use_allocated_capacity(app):
    """BR-3.4: Teklif sahibi kendisine ayrılan kontenjanı kullanabilir."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        assert services.get_available_capacity(701) == 0

        ticket_id = services.accept_waitlist_offer(offer_id, 903)

        assert ticket_id > 0
        assert services.count_pending_waitlist_offers(701) == 0
        assert services.get_remaining_capacity(701) == 0


def test_join_waitlist_when_capacity_allocated_to_offer(app):
    """BR-3.4: Boş yer teklife ayrılmışsa bekleme listesine katılınabilir."""
    with app.app_context():
        db = get_db()
        _prepare_decline_offer_test(db)

        db.execute(
            "DELETE FROM waitlist WHERE user_id = ? AND event_id = ?",
            (902, 701),
        )
        db.commit()

        services.join_waitlist(902, 701)

        assert services.is_user_on_waitlist(902, 701)


def test_concurrent_purchase_respects_offer_capacity(app):
    """BR-3.4: Eşzamanlı satışlar teklif kontenjanını kullanamaz."""
    with app.app_context():
        db = get_db()
        _prepare_decline_offer_test(db)

        db.execute(
            "UPDATE events SET capacity = 2 WHERE id = ?",
            (701,),
        )
        db.commit()

    def purchase(user_id):
        with app.app_context():
            try:
                services.purchase_ticket(701, user_id)
                return True
            except ValueError:
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(purchase, [902, 904]))

    assert results.count(True) == 1
    assert results.count(False) == 1

    with app.app_context():
        assert services.count_active_tickets(701) == 1
        assert services.count_pending_waitlist_offers(701) == 1
        assert services.get_available_capacity(701) == 0


def test_concurrent_offer_acceptance_creates_single_ticket(app):
    """BR-3.4: Aynı teklif eşzamanlı olarak iki kez kullanılamaz."""
    with app.app_context():
        offer_id = _prepare_decline_offer_test(get_db())

    def accept(_):
        with app.app_context():
            try:
                services.accept_waitlist_offer(offer_id, 903)
                return True
            except ValueError:
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(accept, range(2)))

    assert results.count(True) == 1
    assert results.count(False) == 1

    with app.app_context():
        assert services.count_user_tickets_for_event(903, 701) == 1
        assert services.count_pending_waitlist_offers(701) == 0


def test_concurrent_waitlist_join_prevents_duplicate(app):
    """BR-3.4: Aynı kullanıcı eşzamanlı olarak iki kez kaydolamaz."""
    with app.app_context():
        _seed_waitlist_offer_event(get_db())
        services.purchase_ticket(701, 902)

    def join(_):
        with app.app_context():
            try:
                services.join_waitlist(903, 701)
                return True
            except ValueError:
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(join, range(2)))

    assert results.count(True) == 1
    assert results.count(False) == 1

    with app.app_context():
        row = (
            get_db()
            .execute(
                """
            SELECT COUNT(*) AS total
            FROM waitlist
            WHERE user_id = ? AND event_id = ?
            """,
                (903, 701),
            )
            .fetchone()
        )

        assert row["total"] == 1


def test_expired_pending_offer_preserves_capacity(app):
    """BR-3.4: Zaman aşımı işlenmeden teklif hakkı satılamaz."""
    with app.app_context():
        db = get_db()
        offer_id = _prepare_decline_offer_test(db)

        db.execute(
            """
            UPDATE waitlist_offers
            SET expires_at = datetime('now', '-1 minute')
            WHERE id = ?
            """,
            (offer_id,),
        )
        db.commit()

        assert services.get_available_capacity(701) == 0

        with pytest.raises(ValueError, match="Kontenjan dolu"):
            services.purchase_ticket(701, 902)

        assert services.expire_waitlist_offers(15) == 1

        offers = services.get_waitlist_offers(904)

        assert len(offers) == 1
        assert services.get_available_capacity(701) == 0


def test_pending_offer_does_not_affect_other_event(app):
    """BR-3.4: Teklifler yalnızca ilgili etkinliğin kapasitesini etkiler."""
    with app.app_context():
        db = get_db()
        _prepare_decline_offer_test(db)

        _seed_event(db, 702)
        db.commit()

        assert services.count_pending_waitlist_offers(701) == 1
        assert services.count_pending_waitlist_offers(702) == 0

        assert services.get_available_capacity(702) == (services.get_remaining_capacity(702))
