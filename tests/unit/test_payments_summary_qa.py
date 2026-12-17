"""Sipariş özeti, tarih ve TL biçimlendirme için QA birim testleri (TG-278).

Teknikler: Denklik sınıfı bölümleme ve sınır değer analizi.
"""

import pytest

from app import create_app
from app.core.db import get_db, init_db
from app.payments import services


@pytest.fixture
def app(tmp_path):
    """Her test için temiz geçici veritabanı."""
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})
    with app.app_context():
        init_db()
    return app


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, "Belirtilmedi"),  # Eksik değer sınıfı
        ("   ", "Belirtilmedi"),  # Boşluk sınıfı
        ("2026-12-28T10:30", "28.12.2026 10:30"),  # Geçerli ISO tarih
        ("invalid-date", "invalid-date"),  # Geçersiz biçim: ham metin korunur
    ],
)
def test_format_event_datetime_variants(value, expected):
    """Etkinlik tarihi geçerli ve geçersiz girdilerde doğru biçimlenir."""
    assert services._format_event_datetime(value) == expected


@pytest.mark.parametrize(
    "amount, expected",
    [
        (0, "0 TL"),  # Sınır: sıfır tam sayı
        (150.0, "150 TL"),  # Tam sayıya denk ondalık
        (149.5, "149.50 TL"),  # Kuruşlu tutar
    ],
)
def test_format_tl_variants(amount, expected):
    """TL tutarları tam sayı ve kuruşlu değerler için doğru formatlanır."""
    assert services.format_tl(amount) == expected


@pytest.mark.parametrize(
    "seat_price, expected_unit",
    [
        (None, 200.0),  # Parametre yok: veritabanı fiyatı kullanılır
        (250, 250.0),  # Geçerli pozitif fiyat sınıfı
        (0, 200.0),  # Sınır: sıfır fiyat -> veritabanı fiyatına döner
        (-50, 200.0),  # Geçersiz sınıf: negatif fiyat -> veritabanı fiyatına döner
        ("abc", 200.0),  # Geçersiz tür: sayısal olmayan -> veritabanı fiyatına döner
    ],
)
def test_build_order_summary_seat_price_boundaries(app, seat_price, expected_unit):
    """Sipariş özeti geçerli, sıfır, negatif ve geçersiz birim fiyatları doğru ele alır."""
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (10, 'qa-org@example.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (10, 'QA Salon', 'İstanbul', 100)"
        )
        db.execute(
            "INSERT INTO events (id, organizer_id, title, category, venue_id, "
            "start_time, end_time, capacity, price, status) "
            "VALUES (10, 10, 'QA Etkinliği', 'Teknoloji', 10, "
            "'2026-12-28T14:00', '2026-12-28T16:00', 50, 200, 'published')"
        )
        db.commit()

        summary = services.build_order_summary(
            seats=["A1", " A2 ", ""],
            event_id=10,
            seat_price=seat_price,
        )

    assert summary["event_id"] == 10
    assert summary["event_title"] == "QA Etkinliği"
    assert summary["event_datetime"] == "28.12.2026 14:00"
    assert summary["seats"] == ["A1", "A2"]
    assert summary["seat_price"] == expected_unit
    assert summary["total_amount"] == round(2 * expected_unit, 2)
