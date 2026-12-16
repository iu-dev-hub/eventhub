
"""TG-307: Events -> Tickets/Payments entegrasyon sözleşmesi testleri."""

import pytest

from app.core.db import get_db
from app.events import services

pytestmark = pytest.mark.integration


def test_published_event_exposes_tickets_payments_contract(app):
    """TG-307: Yayınlanmış etkinlik gerekli entegrasyon alanlarını sağlar."""
    with app.app_context():
        db = get_db()

        db.execute(
            "INSERT INTO users "
            "(id, email, password_hash, role, organizer_approved) "
            "VALUES (307, 'tg307@example.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (307, 'TG-307 Test Salonu', 'Test Adresi', 100)"
        )
        db.execute(
            "INSERT INTO events "
            "(id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (307, 'TG-307 Test Etkinliği', 'Eğitim', 307, "
            "'2027-06-15T10:00', '2027-06-15T12:00', "
            "80, 150, 'published', 307)"
        )
        db.commit()

        event = services.get_event_detail(db, 307)

        assert event is not None

        # Tickets / Payments için gerekli alanlar
        assert event["id"] == 307
        assert event["capacity"] == 80
        assert event["start_time"] == "2027-06-15T10:00"
        assert event["price"] == 150
        assert event["status"] == "published"
        assert event["organizer_id"] == 307

        # Etkinlik ve salon detayları
        assert event["title"] == "TG-307 Test Etkinliği"
        assert event["category"] == "Eğitim"
        assert event["venue_id"] == 307
        assert event["end_time"] == "2027-06-15T12:00"
        assert event["venue_name"] == "TG-307 Test Salonu"
        assert event["venue_address"] == "Test Adresi"
        assert event["venue_capacity"] == 100


def test_cancelled_event_not_publicly_available(app):
    """TG-307: İptal edilmiş etkinlik katılımcıya açık değildir."""
    with app.app_context():
        db = get_db()

        db.execute(
            "INSERT INTO users "
            "(id, email, password_hash, role, organizer_approved) "
            "VALUES (308, 'tg308@example.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (308, 'TG-307 İptal Salonu', 'Test Adresi', 100)"
        )
        db.execute(
            "INSERT INTO events "
            "(id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (308, 'İptal Edilmiş Etkinlik', 'Eğitim', 308, "
            "'2027-06-15T10:00', '2027-06-15T12:00', "
            "80, 150, 'cancelled', 308)"
        )
        db.commit()

        # İptal edilen etkinlik anonim kullanıcıya gösterilmemeli.
        public_event = services.get_event_detail(db, 308)

        # Etkinlik sahibi iptal edilen etkinliğini görebilmeli.
        owner_event = services.get_event_detail(
            db,
            308,
            user_id=308,
            user_role="organizer",
        )

        assert public_event is None
        assert owner_event is not None
        assert owner_event["status"] == "cancelled"
