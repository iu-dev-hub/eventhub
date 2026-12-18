"""Entegrasyon testleri: Adım 3 (Events->Tickets, limit=2, 1 saat) ve Adım 4 (indirim, 15 dk)."""

from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.core.db import get_db, init_db, seed_db
from app.payments import services as payment_services
from app.tickets import services as ticket_services


@pytest.fixture
def app_with_seed(tmp_path, monkeypatch):
    monkeypatch.setattr(payment_services, "LOG_FILE", tmp_path / "payment_logs.json")
    payment_services.clear_failed_attempts()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "int_step34.sqlite")})
    with app.app_context():
        init_db()
        seed_info = seed_db()
    return app, seed_info


def test_event_detail_buy_link_opens_tickets_with_event_data(app_with_seed):
    """Adım 3: /tickets/select/<event_id> gerçek etkinlik verisiyle açılır."""
    app, seed_info = app_with_seed
    client = app.test_client()
    far_id = seed_info["far_event_id"]

    resp = client.get(f"/tickets/select/{far_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Erken Kayıt Teknoloji Zirvesi" in html
    assert "Ana Konferans Salonu" in html
    assert "200.0 TL" in html or "200 TL" in html
    assert "En fazla 2 bilet" in html


def test_ticket_limit_boundary_one_two_three_br_3_1(app_with_seed):
    """Adım 3 (BR-3.1): 1 ve 2 bilet alınabilir, 3. bilet engellenir."""
    app, seed_info = app_with_seed
    far_id = seed_info["far_event_id"]
    user_id = seed_info["user_id"]

    with app.app_context():
        t1 = ticket_services.purchase_ticket(far_id, user_id)
        t2 = ticket_services.purchase_ticket(far_id, user_id)
        assert t1 > 0 and t2 > t1
        with pytest.raises(ValueError, match="2"):
            ticket_services.purchase_ticket(far_id, user_id)


def test_sales_close_within_one_hour_and_waitlist_when_full(app_with_seed):
    """Adım 3 (BR-3.2, BR-3.3): 1 saatten yakın etkinlikte satış kapanır; doluysa waitlist."""
    app, seed_info = app_with_seed
    near_id = seed_info["near_event_id"]
    far_id = seed_info["far_event_id"]
    user_id = seed_info["user_id"]
    student_id = seed_info["student_id"]

    with app.app_context():
        with pytest.raises(ValueError, match="1 saat"):
            ticket_services.purchase_ticket(near_id, user_id)

        # Kontenjanı 1 olan bir etkinlikte 1 bilet alınınca kalan 0 olur ve waitlist'e girilebilir
        db = get_db()
        db.execute("UPDATE events SET capacity = 1 WHERE id = ?", (far_id,))
        db.commit()
        ticket_services.purchase_ticket(far_id, user_id)
        assert ticket_services.get_remaining_capacity(far_id) == 0

        ticket_services.join_waitlist(student_id, far_id)
        assert ticket_services.is_user_on_waitlist(student_id, far_id) is True


def test_lock_duration_aligned_and_discounts_applied_br_3_5_br_4_1_br_4_2(app_with_seed):
    """Adım 4: 15 dk kilit, erken kayıt (%20) ve öğrenci (%25) indirimleri, başarı/iptal akışı."""
    assert payment_services.LOCK_MINUTES == 15
    assert ticket_services.PAYMENT_TIMEOUT_MINUTES == 15

    app, seed_info = app_with_seed
    far_id = seed_info["far_event_id"]  # +20 gün, 200 TL
    user_id = seed_info["user_id"]
    student_id = seed_info["student_id"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    with app.app_context():
        # 1. Normal kullanıcı (+20 gün => %20 erken kayıt: 200 -> 160 TL)
        ok, _, expires = payment_services.lock_seats(
            ["S1"], event_id=far_id, user_id=user_id, now=now
        )
        assert ok is True
        assert expires == now + timedelta(minutes=15)

        ticket_services.reserve_ticket(far_id, user_id)
        res_user = payment_services.process_payment(
            "4242424242424242", 200, ["S1"], event_id=far_id, user_id=user_id, now=now
        )
        assert res_user["success"] is True

        db = get_db()
        pay_row = db.execute("SELECT amount FROM payments ORDER BY id DESC LIMIT 1").fetchone()
        assert pay_row["amount"] == 160.0
        t_row = db.execute(
            "SELECT status, qr_code FROM tickets WHERE user_id = ? AND event_id = ?",
            (user_id, far_id),
        ).fetchone()
        assert t_row["status"] == "paid"
        assert t_row["qr_code"] == res_user["ticketCode"]

        # 2. Öğrenci kullanıcı (+20 gün + öğrenci => 200 * 0.80 * 0.75 = 120 TL)
        ok_s, _, _ = payment_services.lock_seats(
            ["S2"], event_id=far_id, user_id=student_id, now=now
        )
        assert ok_s is True
        res_student = payment_services.process_payment(
            "4242424242424242", 200, ["S2"], event_id=far_id, user_id=student_id, now=now
        )
        assert res_student["success"] is True
        pay_s = db.execute("SELECT amount FROM payments ORDER BY id DESC LIMIT 1").fetchone()
        assert pay_s["amount"] == 120.0

        # 3. Başarısız ödeme (0000) -> reserved bilet cancelled olur ve kontenjan geri açılır
        before_rem = ticket_services.get_remaining_capacity(far_id)
        ticket_services.reserve_ticket(far_id, user_id)
        assert ticket_services.get_remaining_capacity(far_id) == before_rem - 1

        payment_services.lock_seats(["S3"], event_id=far_id, user_id=user_id, now=now)
        res_fail = payment_services.process_payment(
            "4242424242420000", 160, ["S3"], event_id=far_id, user_id=user_id, now=now
        )
        assert res_fail["success"] is False
        assert ticket_services.get_remaining_capacity(far_id) == before_rem
