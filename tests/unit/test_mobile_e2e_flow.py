"""End-to-end mobile flow, packaging, and UI navigation tests (TG-336)."""

import json
import shutil
import urllib.error
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import pytest

from mobile_client.build_package import build_zipapp
from mobile_client.core.routes import (
    ROUTE_EVENT_DETAIL,
    ROUTE_EVENTS,
    ROUTE_LOGIN,
    ROUTE_PAYMENT,
    ROUTE_PAYMENT_SUCCESS,
    ROUTE_TICKET_DETAIL,
    ROUTE_TICKETS,
)
from mobile_client.services.api_client import BackendApiClient
from mobile_client.services.auth_service import AuthService
from mobile_client.services.checkout_service import CheckoutService
from mobile_client.services.event_service import DEFAULT_API_DIR, EventService, parse_iso_datetime
from mobile_client.services.my_tickets_service import MyTicketsService
from mobile_client.services.participation_service import ParticipationService

MOCK_FILES = (
    "events.json",
    "venues.json",
    "seats.json",
    "tickets.json",
    "payments.json",
    "users.json",
)


class _OfflineOpener:
    def open(self, _req: Any, timeout: float = 3.0) -> Any:
        raise urllib.error.URLError("offline-e2e")


@pytest.fixture
def e2e_api_dir(tmp_path: Path) -> Path:
    """Depodaki mock JSON verilerinin izole E2E kopyası."""
    for name in MOCK_FILES:
        src = DEFAULT_API_DIR / name
        if src.exists():
            shutil.copy(src, tmp_path / name)
    return tmp_path


def _pick_test_event_and_seat(api_dir: Path) -> Dict[str, Any]:
    events = json.loads((api_dir / "events.json").read_text(encoding="utf-8"))
    seats = json.loads((api_dir / "seats.json").read_text(encoding="utf-8"))
    for ev in events:
        if ev.get("status") != "published" or float(ev.get("price", 0.0)) <= 0:
            continue
        ev_seats = [
            s["seat_code"]
            for s in seats
            if s.get("event_id") == ev["id"] and s.get("status") == "available"
        ]
        if len(ev_seats) >= 1:
            return {"event": ev, "seats": ev_seats}
    raise AssertionError("Uygun yayında ücretli etkinlik ve boş koltuk bulunamadı.")


def test_mobile_end_to_end_happy_path_with_offline_fallback(e2e_api_dir: Path):
    """Kayıt -> Giriş -> Etkinlik -> Koltuk -> Ödeme -> Biletlerim -> QR & İptal E2E akışı."""
    offline_client = BackendApiClient(
        base_url="https://example.test",
        opener=_OfflineOpener(),
    )
    auth = AuthService(users_file=e2e_api_dir / "users.json", api_client=offline_client)
    events_svc = EventService(
        events_json_path=e2e_api_dir / "events.json",
        api_client=offline_client,
    )
    part_svc = ParticipationService(api_dir=e2e_api_dir, api_client=offline_client)
    checkout_svc = CheckoutService(
        api_dir=e2e_api_dir,
        participation_service=part_svc,
        api_client=offline_client,
    )
    tickets_svc = MyTicketsService(api_dir=e2e_api_dir)

    # 1. Kayıt ve giriş
    reg = auth.register(
        first_name="Demo",
        last_name="Katilimci",
        email="demo.e2e@eventhub.com",
        password="Password123!",
        password_confirm="Password123!",
        role="participant",
        terms_accepted=True,
    )
    assert reg.success is True
    login = auth.login("demo.e2e@eventhub.com", "Password123!")
    assert login.success is True
    assert login.user is not None
    user_id = login.user.id

    # 2. Etkinlik listeleme ve arama (BR-5.1)
    published_events = events_svc.get_events(only_published=True)
    assert len(published_events) >= 1
    assert events_svc.last_fallback_message

    # 3. Etkinlik detayı ve koltuk rezervasyonu (BR-3.5)
    picked = _pick_test_event_and_seat(e2e_api_dir)
    target_event = picked["event"]
    target_seat = picked["seats"][0]
    event_start = parse_iso_datetime(target_event["start_time"])
    demo_now = event_start - timedelta(days=10)

    res = part_svc.reserve_seats_for_purchase(
        event_id=target_event["id"],
        seat_codes=[target_seat],
        user_id=user_id,
        now=demo_now,
        persist=False,
    )
    assert res.success is True
    assert res.redirect_route == ROUTE_PAYMENT

    # 4. Ödeme tamamlama ve QR üretimi (BR-5.4, BR-3.6)
    paid = checkout_svc.complete_checkout(
        event_id=target_event["id"],
        category_code="standard",
        quantity=1,
        seat_codes=[target_seat],
        card_holder="Demo Katilimci",
        card_number="4111111111111111",
        expiry="12/29",
        cvv="123",
        user_id=user_id,
        now=demo_now,
        persist=True,
    )
    assert paid.success is True
    assert paid.redirect_route == ROUTE_PAYMENT_SUCCESS
    assert len(paid.qr_codes) == 1

    # 5. Biletlerim ve QR detay + iptal (BR-4.4)
    grouped = tickets_svc.get_user_tickets(user_id=user_id)
    new_ticket = next(
        (item.ticket for item in grouped["active"] if item.ticket.qr_code == paid.qr_codes[0]),
        None,
    )
    assert new_ticket is not None

    detail = tickets_svc.get_ticket_detail(ticket_id=new_ticket.id, user_id=user_id)
    assert detail is not None and detail.can_cancel is True

    cancelled = tickets_svc.cancel_ticket(
        ticket_id=new_ticket.id,
        user_id=user_id,
        now=demo_now,
        persist=True,
    )
    assert cancelled.success is True
    assert cancelled.refund_percentage == 100
    after = tickets_svc.get_user_tickets(user_id=user_id)
    assert new_ticket.id not in [item.ticket.id for item in after["active"]]
    assert new_ticket.id in [item.ticket.id for item in after["past"]]


def test_mobile_e2e_error_rules_and_limits(e2e_api_dir: Path):
    """BR-1.5, BR-3.1 ve BR-4.3 hata senaryoları E2E akışta doğrulanır."""
    auth = AuthService(users_file=e2e_api_dir / "users.json")
    org_reg = auth.register(
        first_name="Org",
        last_name="Bekleyen",
        email="org.pending@eventhub.com",
        password="Password123!",
        password_confirm="Password123!",
        role="organizer",
        terms_accepted=True,
    )
    assert org_reg.success is True
    org_login = auth.login("org.pending@eventhub.com", "Password123!")
    assert org_login.success is False
    assert org_login.error_code == "organizer_not_approved"

    picked = _pick_test_event_and_seat(e2e_api_dir)
    target_event = picked["event"]
    part_svc = ParticipationService(api_dir=e2e_api_dir)
    checkout_svc = CheckoutService(api_dir=e2e_api_dir, participation_service=part_svc)
    demo_now = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)

    # BR-3.1: 3 koltuk seçimi reddedilmeli
    too_many = part_svc.reserve_seats_for_purchase(
        event_id=target_event["id"],
        seat_codes=["A1", "A2", "A3"],
        user_id=999,
        now=demo_now,
    )
    assert too_many.success is False
    assert too_many.error_code == "MAX_TICKETS_EXCEEDED"

    # BR-4.3: ...0000 test kartı reddedilmeli
    bad_card = checkout_svc.complete_checkout(
        event_id=target_event["id"],
        category_code="standard",
        quantity=1,
        seat_codes=[picked["seats"][0]],
        card_holder="Test Kart",
        card_number="4111111111110000",
        expiry="12/29",
        cvv="123",
        user_id=999,
        now=demo_now,
        persist=False,
    )
    assert bad_card.success is False
    assert bad_card.error_code == "INVALID_CARD"


def test_mobile_views_e2e_routing_with_flet(e2e_api_dir: Path):
    """Flet kuruluysa tüm ekran rotalarının E2E görünüm oluşturması doğrulanır."""
    pytest.importorskip("flet")
    from mobile_client.main import build_view_for_route

    auth = AuthService(users_file=e2e_api_dir / "users.json")
    events_svc = EventService(events_json_path=e2e_api_dir / "events.json")
    part_svc = ParticipationService(api_dir=e2e_api_dir)
    checkout_svc = CheckoutService(api_dir=e2e_api_dir, participation_service=part_svc)
    tickets_svc = MyTicketsService(api_dir=e2e_api_dir)

    for route in (
        ROUTE_LOGIN,
        ROUTE_EVENTS,
        ROUTE_EVENT_DETAIL,
        ROUTE_PAYMENT,
        ROUTE_PAYMENT_SUCCESS,
        ROUTE_TICKETS,
        ROUTE_TICKET_DETAIL,
    ):
        view = build_view_for_route(
            route,
            auth_service=auth,
            event_service=events_svc,
            participation_service=part_svc,
            checkout_service=checkout_svc,
            my_tickets_service=tickets_svc,
            selected_event_id=2,
            selected_ticket_id=1,
        )
        assert view.route == route


def test_build_zipapp_creates_runnable_package(tmp_path: Path):
    """Paketleme aracı mobile_client ve fallback JSON dosyalarını içeren .pyz üretmelidir."""
    out_file = tmp_path / "eventhub-mobile.pyz"
    artifact = build_zipapp(output_path=out_file)

    assert artifact.exists()
    assert artifact.stat().st_size > 0
    with zipfile.ZipFile(artifact, "r") as zf:
        names = set(zf.namelist())
    assert "__main__.py" in names
    assert "mobile_client/main.py" in names
    assert "app/api/events.json" in names
