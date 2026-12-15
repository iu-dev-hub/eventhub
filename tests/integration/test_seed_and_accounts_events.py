"""Entegrasyon testleri: Adım 1 (init-db / seed-db) ve Adım 2 (Accounts + Events BR-1.5, arama)."""

from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.accounts.services import register_user
from app.core.db import get_db


@pytest.fixture
def app(tmp_path):
    """Boş veritabanıyla test uygulaması oluşturur."""
    db_path = tmp_path / "seed_test.sqlite"
    application = create_app({"TESTING": True, "DATABASE": str(db_path)})
    runner = application.test_cli_runner()
    res_init = runner.invoke(args=["init-db"])
    assert res_init.exit_code == 0
    res_seed = runner.invoke(args=["seed-db"])
    assert res_seed.exit_code == 0
    return application


def test_seed_db_populates_required_entities_and_is_idempotent(app):
    """Adım 1: seed-db yönetici, organizatör, öğrenci, kullanıcı, salon ve 2 etkinlik ekler."""
    with app.app_context():
        db = get_db()
        users = db.execute(
            "SELECT email, role, organizer_approved, is_student FROM users"
        ).fetchall()
        by_email = {row["email"]: row for row in users}

        assert by_email["admin@eventhub.local"]["role"] == "admin"
        assert by_email["organizer@eventhub.local"]["role"] == "organizer"
        assert by_email["organizer@eventhub.local"]["organizer_approved"] == 1
        assert by_email["student@eventhub.local"]["role"] == "participant"
        assert by_email["student@eventhub.local"]["is_student"] == 1
        assert by_email["user@eventhub.local"]["role"] == "participant"
        assert by_email["user@eventhub.local"]["is_student"] == 0

        venues = db.execute("SELECT * FROM venues").fetchall()
        assert len(venues) == 1
        assert venues[0]["capacity"] == 100

        events = db.execute("SELECT title, start_time, status FROM events ORDER BY id").fetchall()
        assert len(events) == 2
        assert all(ev["status"] == "published" for ev in events)

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        starts = [datetime.fromisoformat(ev["start_time"]) for ev in events]
        assert any(s - now >= timedelta(days=14) for s in starts)
        assert any(timedelta(0) < s - now < timedelta(hours=1) for s in starts)

    # İkinci kez çalıştırıldığında hata vermez ve kayıtları çoğaltmaz
    runner = app.test_cli_runner()
    res_again = runner.invoke(args=["seed-db"])
    assert res_again.exit_code == 0
    with app.app_context():
        db = get_db()
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 4
        assert db.execute("SELECT COUNT(*) FROM venues").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2


def test_approved_vs_unapproved_organizer_and_user_search_visibility(app):
    """Adım 2: BR-1.5 organizatör onayı ve normal kullanıcı arama görünürlüğünü doğrular."""
    with app.app_context():
        unapproved = register_user(
            "pending-org@eventhub.local",
            "Pending1234",
            role="organizer",
            first_name="Onaysız",
            last_name="Organizatör",
        )
        venue_id = get_db().execute("SELECT id FROM venues LIMIT 1").fetchone()["id"]

    # 1. Onaylı organizatör giriş yapar, yeni etkinlik oluşturur ve yayınlar
    org_client = app.test_client()
    login_org = org_client.post(
        "/accounts/login",
        json={"email": "organizer@eventhub.local", "password": "Organizer1234"},
    )
    assert login_org.status_code == 200

    future_start = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M")
    future_end = (datetime.now() + timedelta(days=30, hours=2)).strftime("%Y-%m-%dT%H:%M")

    create_pub_resp = org_client.post(
        "/events/create",
        data={
            "title": "Onaylı Yeni Etkinlik",
            "category": "Müzik",
            "venue_id": str(venue_id),
            "start_time": future_start,
            "end_time": future_end,
            "capacity": "60",
            "price": "150",
        },
    )
    assert create_pub_resp.status_code == 302

    # Bir de taslak etkinlik oluşturalım (yayınlanmamış)
    draft_start = (datetime.now() + timedelta(days=35)).strftime("%Y-%m-%dT%H:%M")
    draft_end = (datetime.now() + timedelta(days=35, hours=2)).strftime("%Y-%m-%dT%H:%M")
    org_client.post(
        "/events/create",
        data={
            "title": "Gizli Taslak Etkinlik",
            "category": "Müzik",
            "venue_id": str(venue_id),
            "start_time": draft_start,
            "end_time": draft_end,
            "capacity": "40",
            "price": "100",
        },
    )

    with app.app_context():
        db = get_db()
        pub_ev_id = db.execute(
            "SELECT id FROM events WHERE title = 'Onaylı Yeni Etkinlik'"
        ).fetchone()["id"]

    publish_resp = org_client.post(
        f"/events/{pub_ev_id}/publish",
        headers={"Accept": "application/json"},
    )
    assert publish_resp.status_code == 200
    assert publish_resp.get_json()["event"]["status"] == "published"

    # 2. Onaysız organizatör etkinlik oluşturamaz ve başkasının taslağını yayınlayamaz (BR-1.5)
    unapproved_client = app.test_client()
    login_unapproved = unapproved_client.post(
        "/accounts/login",
        json={"email": unapproved["email"], "password": "Pending1234"},
    )
    assert login_unapproved.status_code == 200

    denied_create = unapproved_client.post(
        "/events/create",
        data={
            "title": "Onaysız Etkinlik",
            "category": "Teknoloji",
            "venue_id": str(venue_id),
            "start_time": (datetime.now() + timedelta(days=40)).strftime("%Y-%m-%dT%H:%M"),
            "end_time": (datetime.now() + timedelta(days=40, hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "capacity": "20",
            "price": "50",
        },
    )
    assert denied_create.status_code == 403

    denied_publish = unapproved_client.post(
        f"/events/{pub_ev_id}/publish",
        headers={"Accept": "application/json"},
    )
    assert denied_publish.status_code == 403

    # 3. Normal kullanıcı aramada yalnızca yayındaki etkinlikleri görür, taslağı görmez
    user_client = app.test_client()
    login_user = user_client.post(
        "/accounts/login",
        json={"email": "user@eventhub.local", "password": "User1234"},
    )
    assert login_user.status_code == 200

    search_all = user_client.get("/events/")
    assert search_all.status_code == 200
    html_all = search_all.get_data(as_text=True)
    assert "Erken Kayıt Teknoloji Zirvesi" in html_all
    assert "Yaklaşan Açılış Semineri" in html_all
    assert "Onaylı Yeni Etkinlik" in html_all
    assert "Gizli Taslak Etkinlik" not in html_all

    search_draft = user_client.get("/events/?q=Gizli+Taslak")
    assert search_draft.status_code == 200
    assert "Gizli Taslak Etkinlik" not in search_draft.get_data(as_text=True)
