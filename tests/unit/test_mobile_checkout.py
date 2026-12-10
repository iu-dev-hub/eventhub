"""Unit tests for mobile ticket category selection and payment checkout flow (TG-239)."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from mobile_client.core.routes import ROUTE_PAYMENT, ROUTE_PAYMENT_SUCCESS, normalize_route
from mobile_client.services.checkout_service import CheckoutService, validate_card_details
from mobile_client.services.participation_service import ReservationResult


@pytest.fixture
def checkout_api_dir(tmp_path: Path) -> Path:
    """Mock JSON dosyaları (events, venues, seats, tickets, payments)."""
    events = [
        {
            "id": 1,
            "title": "Yapay Zeka Zirvesi",
            "category": "Teknoloji",
            "venue_id": 1,
            "start_time": "2099-06-20T12:00:00Z",
            "end_time": "2099-06-20T18:00:00Z",
            "capacity": 20,
            "price": 100.0,
            "status": "published",
            "organizer_id": 1,
        },
        {
            "id": 2,
            "title": "Ücretsiz Topluluk Buluşması",
            "category": "Topluluk",
            "venue_id": 1,
            "start_time": "2099-06-25T14:00:00Z",
            "end_time": "2099-06-25T16:00:00Z",
            "capacity": 50,
            "price": 0.0,
            "status": "published",
            "organizer_id": 1,
        },
    ]
    venues = [
        {
            "id": 1,
            "name": "Konferans Salonu A",
            "address": "İTÜ Ayazağa Kampüsü",
            "capacity": 500,
        }
    ]
    seats = [
        {"id": 1, "event_id": 1, "seat_code": "A1", "status": "available", "locked_until": None},
        {"id": 2, "event_id": 1, "seat_code": "A2", "status": "available", "locked_until": None},
        {"id": 3, "event_id": 1, "seat_code": "A3", "status": "available", "locked_until": None},
    ]
    tickets = []
    payments = []

    (tmp_path / "events.json").write_text(json.dumps(events), encoding="utf-8")
    (tmp_path / "venues.json").write_text(json.dumps(venues), encoding="utf-8")
    (tmp_path / "seats.json").write_text(json.dumps(seats), encoding="utf-8")
    (tmp_path / "tickets.json").write_text(json.dumps(tickets), encoding="utf-8")
    (tmp_path / "payments.json").write_text(json.dumps(payments), encoding="utf-8")
    return tmp_path


def test_dynamic_ticket_categories_loaded_from_mock_json(checkout_api_dir: Path):
    """Bilet türleri ve fiyatları Mock JSON verisinden dinamik okunup listelenmelidir."""
    service = CheckoutService(api_dir=checkout_api_dir)

    paid_cats = service.get_ticket_categories(1)
    assert [c.name for c in paid_cats] == ["Standart", "VIP"]
    assert paid_cats[0].unit_price == 100.0
    assert paid_cats[1].unit_price == 150.0

    free_cats = service.get_ticket_categories(2)
    assert len(free_cats) == 1
    assert free_cats[0].name == "Ücretsiz Katılım"
    assert free_cats[0].unit_price == 0.0


def test_custom_ticket_types_json_overrides_default_categories(checkout_api_dir: Path):
    """ticket_types.json dosyasından özel bilet kategorileri okunabilmelidir."""
    custom_types = [
        {"event_id": 1, "code": "early", "name": "Avantajlı", "price": 80.0},
        {"event_id": 1, "code": "vip", "name": "VIP Sahne Önü", "price": 250.0},
    ]
    (checkout_api_dir / "ticket_types.json").write_text(
        json.dumps(custom_types),
        encoding="utf-8",
    )

    service = CheckoutService(api_dir=checkout_api_dir)
    cats = service.get_ticket_categories(1)
    assert [(c.name, c.unit_price) for c in cats] == [
        ("Avantajlı", 80.0),
        ("VIP Sahne Önü", 250.0),
    ]


def test_instant_total_calculation_updates_with_category_and_quantity(checkout_api_dir: Path):
    """Kategori (Standart/VIP) ve adet değişiminde toplam tutar anlık hesaplanmalıdır."""
    service = CheckoutService(api_dir=checkout_api_dir)
    late_now = datetime(2099, 6, 15, 12, 0, 0, tzinfo=timezone.utc)  # < 14 gün

    s1 = service.calculate_summary(1, "standard", 1, is_student=False, now=late_now)
    assert s1 is not None
    assert s1.final_total == 100.0

    s2 = service.calculate_summary(1, "vip", 2, is_student=False, now=late_now)
    assert s2 is not None
    assert s2.category_name == "VIP"
    assert s2.final_total == 300.0

    # Öğrenci indirimi (%25)
    s3 = service.calculate_summary(1, "vip", 2, is_student=True, now=late_now)
    assert s3 is not None
    assert s3.final_total == 225.0


@pytest.mark.parametrize(
    ("holder", "number", "expiry", "cvv", "expected_ok"),
    [
        ("Ahmet Yılmaz", "1111222233334444", "12/28", "123", True),
        ("Ahmet Yılmaz", "1111 2222 3333 4444", "05/29", "999", True),
        ("", "1111222233334444", "12/28", "123", False),
        ("Ahmet Yılmaz", "1111222233330000", "12/28", "123", False),  # BR-4.3 0000 testi
        ("Ahmet Yılmaz", "111122223333444", "12/28", "123", False),  # 15 hane
        ("Ahmet Yılmaz", "111122223333444a", "12/28", "123", False),  # harf
        ("Ahmet Yılmaz", "1111222233334444", "13/28", "123", False),  # geçersiz ay
        ("Ahmet Yılmaz", "1111222233334444", "12/28", "12", False),  # eksik CVV
    ],
)
def test_card_validation_rules_br_4_3(
    holder: str,
    number: str,
    expiry: str,
    cvv: str,
    expected_ok: bool,
):
    """BR-4.3: 16 haneli kart, 0000 bakiye yetersiz reddi, AA/YY ve 3 haneli CVV doğrulanmalı."""
    ok, _ = validate_card_details(holder, number, expiry, cvv)
    assert ok is expected_ok


def test_complete_checkout_updates_mock_tickets_seats_and_payments(checkout_api_dir: Path):
    """Ödeme onaylandığında tickets.json, seats.json ve payments.json güncellenip onay dönmeli."""
    service = CheckoutService(api_dir=checkout_api_dir)
    late_now = datetime(2099, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

    before_detail = service.participation_service.get_event_detail(1, now=late_now)
    assert before_detail is not None
    assert before_detail.remaining_capacity == 20

    result = service.complete_checkout(
        event_id=1,
        category_code="vip",
        quantity=2,
        seat_codes=["A1", "A2"],
        user_id=10,
        card_holder="Ahmet Yılmaz",
        card_number="1111222233334444",
        expiry="12/28",
        cvv="123",
        now=late_now,
        persist=True,
    )

    assert result.success is True
    assert result.redirect_route == ROUTE_PAYMENT_SUCCESS
    assert result.category_name == "VIP"
    assert result.quantity == 2
    assert result.total_paid == 300.0
    assert len(result.qr_codes) == 2

    # Mock stok/kapasite ve koltuk/ödeme JSON dosyaları güncellenmiş olmalı
    after_detail = service.participation_service.get_event_detail(1, now=late_now)
    assert after_detail is not None
    assert after_detail.remaining_capacity == 18

    tickets_json = json.loads((checkout_api_dir / "tickets.json").read_text(encoding="utf-8"))
    assert len(tickets_json) == 2
    assert all(t["status"] == "paid" and t["category"] == "VIP" for t in tickets_json)

    seats_json = json.loads((checkout_api_dir / "seats.json").read_text(encoding="utf-8"))
    seat_statuses = {s["seat_code"]: s["status"] for s in seats_json}
    assert seat_statuses == {"A1": "sold", "A2": "sold", "A3": "available"}

    payments_json = json.loads((checkout_api_dir / "payments.json").read_text(encoding="utf-8"))
    assert len(payments_json) == 1
    assert payments_json[0]["amount"] == 300.0
    assert payments_json[0]["card_last4"] == "4444"


def test_free_event_checkout_succeeds_without_card_br_4_6(checkout_api_dir: Path):
    """BR-4.6: Ücretsiz etkinliklerde kart bilgisi olmadan satın alma tamamlanmalıdır."""
    service = CheckoutService(api_dir=checkout_api_dir)
    late_now = datetime(2099, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

    result = service.complete_checkout(
        event_id=2,
        category_code="free",
        quantity=1,
        user_id=11,
        now=late_now,
        persist=True,
    )

    assert result.success is True
    assert result.total_paid == 0.0
    assert result.redirect_route == ROUTE_PAYMENT_SUCCESS


def test_checkout_rejects_above_max_2_tickets_br_3_1(checkout_api_dir: Path):
    """BR-3.1: Ödeme akışında 2'den fazla bilet seçimi reddedilmelidir."""
    service = CheckoutService(api_dir=checkout_api_dir)
    late_now = datetime(2099, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

    res = service.complete_checkout(
        event_id=1,
        category_code="standard",
        quantity=3,
        user_id=15,
        card_holder="Ahmet Yılmaz",
        card_number="1111222233334444",
        expiry="12/28",
        cvv="123",
        now=late_now,
        persist=True,
    )
    assert res.success is False
    assert res.error_code == "MAX_TICKETS_EXCEEDED"


def test_checkout_routes_normalize():
    """/payment ve /payment-success rotaları normalize_route tarafından korunmalıdır."""
    assert normalize_route(ROUTE_PAYMENT) == ROUTE_PAYMENT
    assert normalize_route(ROUTE_PAYMENT_SUCCESS) == ROUTE_PAYMENT_SUCCESS


def test_checkout_and_success_views_with_flet(checkout_api_dir: Path):
    """Flet kuruluysa kategori/adet seçimi, anlık fiyat güncelleme ve onay ekranı doğrulanır."""
    pytest.importorskip("flet")
    from mobile_client.views.checkout_view import (
        build_checkout_payment_view,
        build_payment_success_view,
    )

    service = CheckoutService(api_dir=checkout_api_dir)
    completed = []
    reservation = ReservationResult(
        success=True,
        message="Ayrıldı",
        reserved_seats=["A1"],
        redirect_route=ROUTE_PAYMENT,
        total_price=100.0,
    )
    late_now = datetime(2099, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

    view = build_checkout_payment_view(
        event_id=1,
        reservation=reservation,
        checkout_service=service,
        on_checkout_success=lambda res: completed.append(res),
        user_id=20,
        now=late_now,
        persist=True,
    )

    assert view.route == ROUTE_PAYMENT
    assert "100.00 TL" in view.data["summary_total_text"].value

    # VIP seçip adedi 2 yap -> anlık tutar 300.00 TL olmalı
    view.data["select_category"]("vip")
    view.data["change_quantity"](1)
    assert "300.00 TL" in view.data["summary_total_text"].value

    # Kart bilgilerini girip onayla
    view.data["card_holder_field"].value = "Ahmet Yılmaz"
    view.data["card_number_field"].value = "1111222233334444"
    view.data["card_expiry_field"].value = "12/28"
    view.data["card_cvv_field"].value = "123"
    res = view.data["trigger_checkout"]()

    assert res.success is True
    assert len(completed) == 1
    assert completed[0].redirect_route == ROUTE_PAYMENT_SUCCESS

    success_view = build_payment_success_view(checkout_result=res)
    assert success_view.route == ROUTE_PAYMENT_SUCCESS
