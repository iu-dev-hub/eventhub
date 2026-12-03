"""Unit tests for My Tickets tabs, QR detail, and ticket cancellation UI/service (TG-254)."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from mobile_client.core.routes import ROUTE_TICKET_DETAIL, ROUTE_TICKETS, normalize_route
from mobile_client.services.my_tickets_service import (
    MyTicketsService,
    calculate_refund_percentage,
)


@pytest.fixture
def tickets_api_dir(tmp_path: Path) -> Path:
    """Biletlerim testleri için izole Mock JSON dosyaları."""
    events = [
        {
            "id": 1,
            "title": "Yapay Zeka Konferansı",
            "category": "Teknoloji",
            "venue_id": 1,
            "start_time": "2099-06-20T12:00:00Z",
            "end_time": "2099-06-20T18:00:00Z",
            "capacity": 100,
            "price": 200.0,
            "status": "published",
            "organizer_id": 1,
        },
        {
            "id": 2,
            "title": "Geçmiş Seminer",
            "category": "Eğitim",
            "venue_id": 1,
            "start_time": "2024-05-10T10:00:00Z",
            "end_time": "2024-05-10T12:00:00Z",
            "capacity": 50,
            "price": 100.0,
            "status": "completed",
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
    tickets = [
        {
            "id": 1,
            "event_id": 1,
            "user_id": 2,
            "status": "paid",
            "qr_code": "QR-ACTIVE-001",
            "created_at": "2099-06-01T10:00:00Z",
        },
        {
            "id": 2,
            "event_id": 2,
            "user_id": 2,
            "status": "used",
            "qr_code": "QR-USED-002",
            "created_at": "2024-05-01T10:00:00Z",
        },
        {
            "id": 3,
            "event_id": 1,
            "user_id": 2,
            "status": "cancelled",
            "qr_code": "QR-CANCELLED-003",
            "created_at": "2099-06-02T10:00:00Z",
        },
    ]

    (tmp_path / "events.json").write_text(json.dumps(events), encoding="utf-8")
    (tmp_path / "venues.json").write_text(json.dumps(venues), encoding="utf-8")
    (tmp_path / "tickets.json").write_text(json.dumps(tickets), encoding="utf-8")
    return tmp_path


def test_get_user_tickets_separates_active_and_past_tabs(tickets_api_dir: Path):
    """Aktif (paid/reserved) ve Geçmiş/İptal (used/cancelled/refunded) biletler ayrılmalıdır."""
    service = MyTicketsService(api_dir=tickets_api_dir)
    grouped = service.get_user_tickets(user_id=2)

    assert [item.ticket.id for item in grouped["active"]] == [1]
    assert [item.ticket.id for item in grouped["past"]] == [2, 3]
    assert grouped["active"][0].event_title == "Yapay Zeka Konferansı"
    assert grouped["active"][0].venue_name == "Konferans Salonu A"


def test_get_ticket_detail_returns_qr_and_venue(tickets_api_dir: Path):
    """Bilet detayında etkinlik, konum, QR kodu ve iptal edilebilirlik bilgisi dönmelidir."""
    service = MyTicketsService(api_dir=tickets_api_dir)
    detail = service.get_ticket_detail(ticket_id=1, user_id=2)

    assert detail is not None
    assert detail.ticket.qr_code == "QR-ACTIVE-001"
    assert detail.can_cancel is True
    assert service.get_ticket_detail(ticket_id=999, user_id=2) is None


@pytest.mark.parametrize(
    ("now_str", "expected_pct"),
    [
        ("2099-06-13T12:00:00Z", 100),  # Tam 7 gün -> %100 (BR-4.4)
        ("2099-06-14T12:00:00Z", 50),  # 6 gün -> %50 (BR-4.4)
        ("2099-06-18T12:00:00Z", 50),  # Tam 2 gün -> %50 (BR-4.4)
        ("2099-06-18T12:01:00Z", 0),  # 48 saatten az -> %0 (BR-4.4)
    ],
)
def test_refund_percentage_boundary_values_br_4_4(now_str: str, expected_pct: int):
    """BR-4.4: 7+ gün %100, 2-6 gün %50, <48 saat %0 iade oranı sınır değerleri."""
    now_dt = datetime.fromisoformat(now_str.replace("Z", "+00:00"))
    assert calculate_refund_percentage("2099-06-20T12:00:00Z", now=now_dt) == expected_pct


def test_cancel_ticket_updates_status_and_moves_to_past_tab(tickets_api_dir: Path):
    """Bilet iptal edildiğinde mock JSON güncellenmeli ve bilet Geçmiş sekmesine geçmeli."""
    service = MyTicketsService(api_dir=tickets_api_dir)
    now_dt = datetime(2099, 6, 10, 12, 0, 0, tzinfo=timezone.utc)  # 10 gün var -> %100

    res = service.cancel_ticket(ticket_id=1, user_id=2, now=now_dt, persist=True)
    assert res.success is True
    assert res.refund_percentage == 100
    assert res.refund_amount == 200.0
    assert res.new_status == "cancelled"

    grouped = service.get_user_tickets(user_id=2)
    assert grouped["active"] == []
    assert [item.ticket.id for item in grouped["past"]] == [1, 2, 3]

    # İptal edilmiş bilet tekrar iptal edilememeli
    retry = service.cancel_ticket(ticket_id=1, user_id=2, now=now_dt, persist=True)
    assert retry.success is False


def test_ticket_detail_route_normalizes():
    """/ticket-detail rotası normalize_route tarafından korunmalıdır."""
    assert normalize_route(ROUTE_TICKET_DETAIL) == ROUTE_TICKET_DETAIL
    assert normalize_route(ROUTE_TICKETS) == ROUTE_TICKETS


def test_tickets_and_detail_views_with_flet(tickets_api_dir: Path):
    """Flet kuruluysa sekmeler, QR detay ekranı ve iptal onay diyalogu doğrulanır."""
    pytest.importorskip("flet")
    from mobile_client.views.ticket_detail_view import build_ticket_detail_view
    from mobile_client.views.tickets_view import build_tickets_view

    service = MyTicketsService(api_dir=tickets_api_dir)
    clicked = []

    tickets_view = build_tickets_view(
        my_tickets_service=service,
        on_ticket_click=lambda t: clicked.append(t.id),
        user_id=2,
    )
    assert tickets_view.route == ROUTE_TICKETS
    assert len(tickets_view.data["tickets_column"].controls) == 1

    # Geçmiş / İptal sekmesine geçince 2 bilet görünmeli
    tickets_view.data["select_tab"]("past")
    assert len(tickets_view.data["tickets_column"].controls) == 2

    # Aktif bilet kartına tıklama
    tickets_view.data["select_tab"]("active")
    tickets_view.data["tickets_column"].controls[0]._handle_click(None)
    assert clicked == [1]

    # Bilet detay ekranı: QR kod ve iptal onay penceresi
    cancelled = []
    detail_view = build_ticket_detail_view(
        ticket_id=1,
        my_tickets_service=service,
        on_cancelled=lambda r: cancelled.append(r),
        user_id=2,
        now=datetime(2099, 6, 10, 12, 0, 0, tzinfo=timezone.utc),
        persist=True,
    )
    assert detail_view.route == ROUTE_TICKET_DETAIL
    assert detail_view.data["qr_code"] == "QR-ACTIVE-001"

    detail_view.data["open_cancel_dialog"]()
    assert detail_view.data["confirm_dialog"].open is True

    res = detail_view.data["confirm_cancel"]()
    assert res.success is True
    assert len(cancelled) == 1
    assert detail_view.data["cancel_button"].visible is False
