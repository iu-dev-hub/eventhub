"""Unit tests for My Tickets tabs, QR detail, and ticket cancellation UI/service (TG-254).

Test verileri elle yazılmaz; doğrudan mock API dosyalarından (``app/api/events.json``,
``app/api/venues.json``, ``app/api/tickets.json``) okunur. İptal işlemi JSON dosyasına
yazdığı için dosyalar önce geçici bir klasöre kopyalanır; böylece depodaki mock veri
değişmez ve beklenen değerler mock veri güncellense bile JSON'dan hesaplanır.
"""

import json
import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List

import pytest

from mobile_client.core.routes import ROUTE_TICKET_DETAIL, ROUTE_TICKETS, normalize_route
from mobile_client.services.event_service import DEFAULT_API_DIR, parse_iso_datetime
from mobile_client.services.my_tickets_service import (
    ACTIVE_STATUSES,
    MyTicketsService,
    calculate_refund_percentage,
)

MOCK_FILES = ("events.json", "venues.json", "tickets.json")


def _load_json(api_dir: Path, name: str) -> List[Dict[str, Any]]:
    return json.loads((api_dir / name).read_text(encoding="utf-8"))


@pytest.fixture
def tickets_api_dir(tmp_path: Path) -> Path:
    """app/api altındaki gerçek mock JSON dosyalarının izole kopyası."""
    for name in MOCK_FILES:
        shutil.copy(DEFAULT_API_DIR / name, tmp_path / name)
    return tmp_path


@pytest.fixture
def mock_data(tickets_api_dir: Path) -> Dict[str, Any]:
    """Mock JSON verisini ve iptal edilebilir örnek bileti hazırlar."""
    events = {e["id"]: e for e in _load_json(tickets_api_dir, "events.json")}
    venues = {v["id"]: v for v in _load_json(tickets_api_dir, "venues.json")}
    tickets = _load_json(tickets_api_dir, "tickets.json")

    cancellable = next(
        t
        for t in tickets
        if t["status"] == "paid"
        and t.get("qr_code")
        and float(events.get(t["event_id"], {}).get("price", 0.0)) > 0
    )
    return {
        "events": events,
        "venues": venues,
        "tickets": tickets,
        "ticket": cancellable,
        "event": events[cancellable["event_id"]],
    }


def test_get_user_tickets_separates_active_and_past_tabs(
    tickets_api_dir: Path, mock_data: Dict[str, Any]
):
    """Aktif (paid/reserved) ve Geçmiş/İptal (used/cancelled/refunded) biletler ayrılmalıdır."""
    service = MyTicketsService(api_dir=tickets_api_dir)

    for user_id in sorted({t["user_id"] for t in mock_data["tickets"]}):
        user_tickets = [t for t in mock_data["tickets"] if t["user_id"] == user_id]
        expected_active = [t["id"] for t in user_tickets if t["status"] in ACTIVE_STATUSES]
        expected_past = [t["id"] for t in user_tickets if t["status"] not in ACTIVE_STATUSES]

        grouped = service.get_user_tickets(user_id=user_id)

        assert [item.ticket.id for item in grouped["active"]] == expected_active
        assert [item.ticket.id for item in grouped["past"]] == expected_past

    ticket = mock_data["ticket"]
    event = mock_data["event"]
    item = next(
        i
        for i in service.get_user_tickets(user_id=ticket["user_id"])["active"]
        if i.ticket.id == ticket["id"]
    )
    assert item.event_title == event["title"]
    assert item.venue_name == mock_data["venues"][event["venue_id"]]["name"]


def test_get_ticket_detail_returns_qr_and_venue(tickets_api_dir: Path, mock_data: Dict[str, Any]):
    """Bilet detayında etkinlik, konum, QR kodu ve iptal edilebilirlik bilgisi dönmelidir."""
    service = MyTicketsService(api_dir=tickets_api_dir)
    ticket = mock_data["ticket"]

    detail = service.get_ticket_detail(ticket_id=ticket["id"], user_id=ticket["user_id"])

    assert detail is not None
    assert detail.ticket.qr_code == ticket["qr_code"]
    assert detail.event_start_time == mock_data["event"]["start_time"]
    assert detail.can_cancel is True

    missing_id = max(t["id"] for t in mock_data["tickets"]) + 1
    assert service.get_ticket_detail(ticket_id=missing_id, user_id=ticket["user_id"]) is None


@pytest.mark.parametrize(
    ("offset", "expected_pct"),
    [
        (timedelta(days=7), 100),  # Tam 7 gün -> %100 (BR-4.4)
        (timedelta(days=6), 50),  # 6 gün -> %50 (BR-4.4)
        (timedelta(days=2), 50),  # Tam 2 gün -> %50 (BR-4.4)
        (timedelta(days=2) - timedelta(minutes=1), 0),  # 48 saatten az -> %0 (BR-4.4)
    ],
)
def test_refund_percentage_boundary_values_br_4_4(
    mock_data: Dict[str, Any], offset: timedelta, expected_pct: int
):
    """BR-4.4: 7+ gün %100, 2-6 gün %50, <48 saat %0 iade oranı sınır değerleri."""
    start_time = mock_data["event"]["start_time"]
    now_dt = parse_iso_datetime(start_time) - offset
    assert calculate_refund_percentage(start_time, now=now_dt) == expected_pct


def test_cancel_ticket_updates_status_and_moves_to_past_tab(
    tickets_api_dir: Path, mock_data: Dict[str, Any]
):
    """Bilet iptal edildiğinde mock JSON güncellenmeli ve bilet Geçmiş sekmesine geçmeli."""
    service = MyTicketsService(api_dir=tickets_api_dir)
    ticket = mock_data["ticket"]
    event = mock_data["event"]
    now_dt = parse_iso_datetime(event["start_time"]) - timedelta(days=10)  # %100 iade

    res = service.cancel_ticket(
        ticket_id=ticket["id"], user_id=ticket["user_id"], now=now_dt, persist=True
    )
    assert res.success is True
    assert res.refund_percentage == 100
    assert res.refund_amount == float(event["price"])
    assert res.new_status == "cancelled"

    persisted = {t["id"]: t for t in _load_json(tickets_api_dir, "tickets.json")}
    assert persisted[ticket["id"]]["status"] == "cancelled"

    grouped = service.get_user_tickets(user_id=ticket["user_id"])
    assert ticket["id"] not in [item.ticket.id for item in grouped["active"]]
    assert ticket["id"] in [item.ticket.id for item in grouped["past"]]

    # İptal edilmiş bilet tekrar iptal edilememeli
    retry = service.cancel_ticket(
        ticket_id=ticket["id"], user_id=ticket["user_id"], now=now_dt, persist=True
    )
    assert retry.success is False


def test_ticket_detail_route_normalizes():
    """/ticket-detail rotası normalize_route tarafından korunmalıdır."""
    assert normalize_route(ROUTE_TICKET_DETAIL) == ROUTE_TICKET_DETAIL
    assert normalize_route(ROUTE_TICKETS) == ROUTE_TICKETS


def test_tickets_and_detail_views_with_flet(tickets_api_dir: Path, mock_data: Dict[str, Any]):
    """Flet kuruluysa sekmeler, QR detay ekranı ve iptal onay diyalogu doğrulanır."""
    pytest.importorskip("flet")
    from mobile_client.views.ticket_detail_view import build_ticket_detail_view
    from mobile_client.views.tickets_view import build_tickets_view

    service = MyTicketsService(api_dir=tickets_api_dir)
    ticket = mock_data["ticket"]
    user_id = ticket["user_id"]
    user_tickets = [t for t in mock_data["tickets"] if t["user_id"] == user_id]
    active_ids = [t["id"] for t in user_tickets if t["status"] in ACTIVE_STATUSES]
    past_count = len(user_tickets) - len(active_ids)
    clicked = []

    tickets_view = build_tickets_view(
        my_tickets_service=service,
        on_ticket_click=lambda t: clicked.append(t.id),
        user_id=user_id,
    )
    assert tickets_view.route == ROUTE_TICKETS
    assert len(tickets_view.data["tickets_column"].controls) == len(active_ids)

    # Geçmiş / İptal sekmesine geçince yalnızca geçmiş biletler (yoksa boş durum mesajı) görünmeli
    tickets_view.data["select_tab"]("past")
    assert len(tickets_view.data["tickets_column"].controls) == max(past_count, 1)

    # Aktif bilet kartına tıklama
    tickets_view.data["select_tab"]("active")
    tickets_view.data["tickets_column"].controls[0]._handle_click(None)
    assert clicked == [active_ids[0]]

    # Bilet detay ekranı: QR kod ve iptal onay penceresi
    cancelled = []
    detail_view = build_ticket_detail_view(
        ticket_id=ticket["id"],
        my_tickets_service=service,
        on_cancelled=lambda r: cancelled.append(r),
        user_id=user_id,
        now=parse_iso_datetime(mock_data["event"]["start_time"]) - timedelta(days=10),
        persist=True,
    )
    assert detail_view.route == ROUTE_TICKET_DETAIL
    assert detail_view.data["qr_code"] == ticket["qr_code"]

    detail_view.data["open_cancel_dialog"]()
    assert detail_view.data["confirm_dialog"].open is True

    res = detail_view.data["confirm_cancel"]()
    assert res.success is True
    assert len(cancelled) == 1
    assert detail_view.data["cancel_button"].visible is False


def test_mock_files_are_not_modified_by_tests(mock_data: Dict[str, Any]):
    """Testler depodaki app/api/tickets.json dosyasını değiştirmemelidir (izole kopya)."""
    original = _load_json(DEFAULT_API_DIR, "tickets.json")
    assert original == mock_data["tickets"]
