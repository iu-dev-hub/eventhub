"""Events taslak oluşturma servisi testleri (PB-08, BR-1.5, BR-2.2)."""

import pytest

from app.core.db import get_db
from app.events import services

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def setup_unit_db(app):
    """Servis testleri için izole DB'de salon ve kullanıcıları hazırla."""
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
                (1, "organizer-unit@example.com", "hash", "organizer", 1),
                (2, "participant-unit@example.com", "hash", "participant", 0),
            ],
        )
        db.commit()


def _draft_fields(**overrides):
    fields = {
        "organizer_id": 1,
        "title": "Örnek Seminer",
        "category": "Eğitim",
        "venue": "Ana Salon",
        "start_time": "2026-12-15T10:00",
        "end_time": "2026-12-15T12:00",
        "capacity": 50,
        "price": 100,
    }
    fields.update(overrides)
    return fields


def test_capacity_exceeds_venue_limit_validation(app):
    """Etkinlik kapasitesi salonun kapasitesini aşamaz."""
    with app.app_context():
        valid, event, errors = services.create_draft_event(
            get_db(), **_draft_fields(capacity=101)
        )

        assert valid is False
        assert event is None
        assert any("kapasite" in error.lower() for error in errors)
        assert get_db().execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_valid_capacity_passes_validation(app):
    """Salon kapasitesini aşmayan etkinlik taslak olarak kaydedilmeli."""
    with app.app_context():
        valid, event, errors = services.create_draft_event(get_db(), **_draft_fields())

        assert valid is True, f"Hatalar: {errors}"
        assert event is not None
        assert event["status"] == "draft"
        assert event["capacity"] == 50


def test_zero_price_is_handled_as_free(app):
    """Sıfır lira tutarı ücretsiz etkinlik olarak saklanmalı."""
    with app.app_context():
        valid, event, errors = services.create_draft_event(
            get_db(), **_draft_fields(price=0)
        )

        assert valid is True, f"Hatalar: {errors}"
        assert event is not None
        assert event["price"] == 0


def test_is_approved_organizer_false_raises_permission_error_and_does_not_save(app):
    """Yetkisiz katılımcının denemesi hata üretmeli, kayıt oluşturmamalı."""
    with app.app_context():
        db = get_db()
        before = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]

        with pytest.raises(services.EventPermissionError):
            services.create_draft_event(db, **_draft_fields(organizer_id=2))

        after = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        assert after == before
