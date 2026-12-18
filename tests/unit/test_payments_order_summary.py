"""Ödeme sayfası sipariş özeti yardımcı fonksiyonları için birim testler (TG-198, TG-256)."""

import pytest

from app import create_app
from app.core.db import get_db, init_db
from app.payments import services


@pytest.fixture
def app_ctx(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test_summary.db")})
    with app.app_context():
        init_db()
        yield app


def test_build_order_summary_uses_event_from_db(app_ctx):
    """Veritabanındaki etkinliğin adı, tarihi ve bilet fiyatı sipariş özetine yansır."""
    db = get_db()
    db.execute(
        "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
        "VALUES (1, 'org@example.com', 'hash', 'organizer', 1)"
    )
    db.execute(
        "INSERT INTO venues (id, name, address, capacity) "
        "VALUES (1, 'Büyük Salon', 'İstanbul', 200)"
    )
    db.execute(
        "INSERT INTO events "
        "(id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) "
        "VALUES (7, 'Bahar Konseri', 'Müzik', 1, '2026-12-20T20:30:00', "
        "'2026-12-20T22:30:00', 100, 225, 'published', 1)"
    )
    db.commit()

    summary = services.build_order_summary(seats=["A1", "A2"], event_id=7)

    assert summary["event_id"] == 7
    assert summary["event_title"] == "Bahar Konseri"
    assert summary["event_datetime"] == "20.12.2026 20:30"
    assert summary["seats"] == ["A1", "A2"]
    assert summary["seat_price"] == 225.0
    assert summary["total_amount"] == 450.0
    assert summary["total_amount_display"] == "450 TL"


def test_build_order_summary_falls_back_when_event_missing(app_ctx):
    """Etkinlik kaydı yoksa güvenli varsayılan değerler kullanılır."""
    summary = services.build_order_summary(seats=["B1", "  ", "B2"], event_id=999)

    assert summary["event_title"] == "EventHub Etkinliği"
    assert summary["event_datetime"] == "Belirtilmedi"
    assert summary["seats"] == ["B1", "B2"]
    assert summary["seat_price"] == 150.0
    assert summary["total_amount"] == 300.0
    assert summary["total_amount_display"] == "300 TL"


def test_build_order_summary_preserves_zero_price_for_free_event(app_ctx):
    """Ücretsiz etkinliklerde (price=0) sipariş özeti 150 TL yerine 0 TL gösterir."""
    db = get_db()
    db.execute(
        "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
        "VALUES (1, 'org@example.com', 'hash', 'organizer', 1)"
    )
    db.execute(
        "INSERT INTO venues (id, name, address, capacity) "
        "VALUES (1, 'Küçük Salon', 'İstanbul', 50)"
    )
    db.execute(
        "INSERT INTO events "
        "(id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) "
        "VALUES (8, 'Ücretsiz Seminer', 'Seminer', 1, '2026-12-20T14:00:00', "
        "'2026-12-20T16:00:00', 50, 0, 'published', 1)"
    )
    db.commit()

    summary = services.build_order_summary(seats=["A1", "A2"], event_id=8)

    assert summary["seat_price"] == 0.0
    assert summary["seat_price_display"] == "0 TL"
    assert summary["total_amount"] == 0.0
    assert summary["total_amount_display"] == "0 TL"


def test_format_tl_and_datetime_helpers():
    """Tutar ve tarih biçimlendiriciler tam/ondalıklı ve boş girdileri doğru işler."""
    assert services.format_tl(150.0) == "150 TL"
    assert services.format_tl(149.5) == "149.50 TL"
    assert services._format_event_datetime(None) == "Belirtilmedi"
    assert services._format_event_datetime("   ") == "Belirtilmedi"
    assert services._format_event_datetime("2026-05-10T18:00:00") == "10.05.2026 18:00"
    assert services._format_event_datetime("10 Mayıs 2026") == "10 Mayıs 2026"
