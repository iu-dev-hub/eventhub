"""Entegrasyon testi: Tüm mobil servislerin mock JSON OLMADAN canlı Flask sunucusuna bağlanması."""

import threading
from datetime import datetime, timedelta, timezone

import pytest
from werkzeug.serving import make_server

from app import create_app
from app.accounts.services import register_user
from app.core.db import get_db, init_db, seed_db
from app.payments import services as payment_services
from mobile_client.services.api_client import BackendApiClient
from mobile_client.services.auth_service import AuthService
from mobile_client.services.checkout_service import CheckoutService
from mobile_client.services.event_service import EventService
from mobile_client.services.my_tickets_service import MyTicketsService
from mobile_client.services.participation_service import ParticipationService
from mobile_client.services.venue_service import VenueService


@pytest.fixture
def live_mobile_server(tmp_path, monkeypatch):
    """Gerçek SQLite + seed-db ile canlı HTTP Flask sunucusu başlatır."""
    monkeypatch.setattr(payment_services, "LOG_FILE", tmp_path / "payment_logs.json")
    payment_services.clear_failed_attempts()
    db_path = tmp_path / "mobile_live.sqlite"
    app = create_app({"TESTING": True, "DATABASE": str(db_path)})
    with app.app_context():
        init_db()
        seed_info = seed_db()
        # Onay bekleyen bir organizatör + ücretsiz bir etkinlik de ekleyelim
        pending_org = register_user(
            "pending-mob@eventhub.local",
            "Pending1234",
            role="organizer",
            first_name="Bekleyen",
            last_name="Org",
        )
        db = get_db()
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0, tzinfo=None)
        free_start = (now + timedelta(days=10)).strftime("%Y-%m-%dT%H:%M")
        free_end = (now + timedelta(days=10, hours=2)).strftime("%Y-%m-%dT%H:%M")
        cur = db.execute(
            "INSERT INTO events "
            "(title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES ('Ücretsiz Mobil Etkinlik', 'Topluluk', ?, ?, ?, 30, 0, 'published', ?)",
            (seed_info["venue_id"], free_start, free_end, seed_info["organizer_id"]),
        )
        free_event_id = int(cur.lastrowid)
        db.commit()

    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {
        "base_url": f"http://127.0.0.1:{server.server_port}",
        "app": app,
        "seed": seed_info,
        "pending_org_id": pending_org["id"],
        "free_event_id": free_event_id,
    }
    server.shutdown()


def test_mobile_all_services_live_strict_no_mock_json(live_mobile_server, tmp_path):
    """Tüm 6 mobil servis strict=True + tek paylaşımlı oturumla sıfır mock JSON ile çalışır."""
    base_url = live_mobile_server["base_url"]
    seed = live_mobile_server["seed"]
    app = live_mobile_server["app"]
    missing_dir = tmp_path / "nonexistent_mock_dir"  # Mock dosyaları HİÇ yok!

    # 1. Öğrenci kullanıcısı ile tam satın alma + Biletlerim + İptal akışı
    client = BackendApiClient(base_url=base_url, strict=True)
    assert client.check_health() is True

    auth = AuthService(users_file=missing_dir / "users.json", api_client=client)
    events = EventService(events_json_path=missing_dir / "events.json", api_client=client)
    part = ParticipationService(
        api_dir=missing_dir,
        event_service=events,
        api_client=client,
    )
    checkout = CheckoutService(
        api_dir=missing_dir,
        participation_service=part,
        api_client=client,
    )
    my_tickets = MyTicketsService(api_dir=missing_dir, api_client=client)

    login_res = auth.login("student@eventhub.local", "Student1234")
    assert login_res.success is True
    assert auth.current_user is not None
    assert auth.restore_session(login_res.token, "student@eventhub.local") is True

    # Yayındaki etkinlikler gerçek sunucudan gelir
    all_evs = events.load_all_events()
    titles = [e.title for e in all_evs]
    assert "Erken Kayıt Teknoloji Zirvesi" in titles
    assert "Ücretsiz Mobil Etkinlik" in titles

    # Etkinlik detayı + koltuk kilitleme + ödeme (gerçek SQLite DB'ye yazar)
    far_id = seed["far_event_id"]
    detail = part.get_event_detail(far_id)
    assert detail is not None
    assert detail.venue_name == "Ana Konferans Salonu"

    cats = checkout.get_ticket_categories(far_id)
    assert any(c.code == "standard" and c.unit_price == 200.0 for c in cats)

    lock_res = part.reserve_seats_for_purchase(
        event_id=far_id,
        seat_codes=["M1"],
        user_id=auth.current_user.id,
        is_student=True,
    )
    assert lock_res.success is True

    pay_res = checkout.complete_checkout(
        event_id=far_id,
        category_code="standard",
        quantity=1,
        user_id=auth.current_user.id,
        is_student=True,
        card_holder="Ogrenci Katilimci",
        card_number="4242424242424242",
        expiry="12/28",
        cvv="123",
        seat_codes=["M1"],
    )
    assert pay_res.success is True
    assert len(pay_res.qr_codes) == 1

    # Ücretsiz etkinlik bileti de gerçek SQLite DB'ye yazar
    free_res = checkout.complete_checkout(
        event_id=live_mobile_server["free_event_id"],
        category_code="free",
        quantity=1,
        user_id=auth.current_user.id,
        is_student=True,
    )
    assert free_res.success is True
    assert len(free_res.qr_codes) == 1

    # Biletlerim gerçek veritabanından gelir ve iptal gerçek DB'de kalıcı olur
    grouped = my_tickets.get_user_tickets(user_id=auth.current_user.id)
    assert len(grouped["active"]) == 2
    target_ticket_id = grouped["active"][0].ticket.id

    cancel_res = my_tickets.cancel_ticket(target_ticket_id, user_id=auth.current_user.id)
    assert cancel_res.success is True
    grouped_after = my_tickets.get_user_tickets(user_id=auth.current_user.id)
    assert len(grouped_after["active"]) == 1
    assert len(grouped_after["past"]) == 1

    # 2. Yönetici oturumu ile Salon ekleme + Organizatör onaylama (gerçek SQLite DB)
    admin_client = BackendApiClient(base_url=base_url, strict=True)
    admin_auth = AuthService(users_file=missing_dir / "users.json", api_client=admin_client)
    venues = VenueService(venues_file=missing_dir / "venues.json", api_client=admin_client)

    admin_login = admin_auth.login("admin@eventhub.local", "Admin1234")
    assert admin_login.success is True

    assert len(venues.list_venues()) == 1
    v_res = venues.create_venue(
        "Canlı Mobil Salon", "Kadıköy, İstanbul", 250, acting_user=admin_auth.current_user
    )
    assert v_res.success is True
    assert len(venues.list_venues()) == 2

    pending = admin_auth.get_pending_organizers()
    assert any(u.id == live_mobile_server["pending_org_id"] for u in pending)
    app_res = admin_auth.approve_organizer(
        live_mobile_server["pending_org_id"], acting_user=admin_auth.current_user
    )
    assert app_res.success is True
    with app.app_context():
        row = (
            get_db()
            .execute(
                "SELECT organizer_approved FROM users WHERE id = ?",
                (live_mobile_server["pending_org_id"],),
            )
            .fetchone()
        )
        assert row["organizer_approved"] == 1
