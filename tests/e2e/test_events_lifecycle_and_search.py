"""TG-311: Events yaşam döngüsü, arama, detay, iptal ve salon E2E testleri.

Kapsam:
- BR-2.1: Yönetici salon oluşturma (/events/venues/create) ve yetkisiz 401/403 HTML ekranı
- BR-1.5 / PR #151: Onaysız organizatörde oluşturma engeli ve Yayınla butonunun gizlenmesi
- BR-2.2/2.3/2.4/2.5 (PB-04, PB-08): Taslak -> yayınlama, saat çakışması ve 60 dk kuralı
- BR-2.6: Başlık (Türkçe I/ı, İ/i), kategori, tarih filtreleme ve Temizle akışı
- BR-2.7: Onay penceresiyle iptal, kırmızı İptal Edildi rozeti, bilet korunması ve gizlilik
- PB-07: Detay sayfası bilgileri, ücretli/ücretsiz fiyatlar ve taslak/iptal 404 gizliliği
"""

import re
from datetime import datetime, timedelta, timezone
from threading import Thread

import pytest
from playwright.sync_api import Page, expect
from werkzeug.serving import make_server

from app.accounts.services import register_user
from app.core.db import get_db

pytestmark = pytest.mark.e2e

PASSWORD = "Password123"
ISTANBUL_TZ = timezone(timedelta(hours=3))


def _future_slot(days_ahead: int, start_hour: int = 10, duration_hours: int = 2):
    base = (datetime.now(ISTANBUL_TZ) + timedelta(days=days_ahead)).replace(
        hour=start_hour, minute=0, second=0, microsecond=0
    )
    end = base + timedelta(hours=duration_hours)
    return (
        base.strftime("%Y-%m-%dT%H:%M"),
        end.strftime("%Y-%m-%dT%H:%M"),
        base.strftime("%Y-%m-%d"),
    )


@pytest.fixture
def events_site(app):
    """Her E2E testi için izole DB, roller ve salonla yerel HTTP sunucusu başlatır."""
    with app.app_context():
        users = {
            name: register_user(f"{name}@example.com", PASSWORD, role=role)["id"]
            for name, role in {
                "admin": "admin",
                "approved": "organizer",
                "pending": "organizer",
                "participant": "participant",
            }.items()
        }
        db = get_db()
        db.execute("UPDATE users SET organizer_approved = 1 WHERE id = ?", (users["approved"],))
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'Beyazıt Kültür Merkezi', 'Beyazıt Meydanı No:1, İstanbul', 120)"
        )
        db.commit()

    with make_server("127.0.0.1", 0, app) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", users
        finally:
            server.shutdown()
            thread.join()


def _sign_in(page: Page, url: str, account: str):
    page.context.clear_cookies()
    page.goto(f"{url}/accounts/login")
    page.locator("#email").fill(f"{account}@example.com")
    page.locator("#password").fill(PASSWORD)
    page.locator("#login-submit-btn").click()
    expect(page).to_have_url(f"{url}/accounts/dashboard")


def _insert_event(
    app,
    *,
    title: str,
    category: str,
    venue_id: int,
    start_time: str,
    end_time: str,
    capacity: int,
    price: float,
    status: str,
    organizer_id: int,
) -> int:
    with app.app_context():
        db = get_db()
        cursor = db.execute(
            "INSERT INTO events "
            "(title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                title,
                category,
                venue_id,
                start_time,
                end_time,
                capacity,
                price,
                status,
                organizer_id,
            ),
        )
        db.commit()
        return cursor.lastrowid


def test_e2e_search_and_filter_events_with_turkish_characters(page: Page, app, events_site):
    """BR-2.6: Başlık (I/ı, İ/i), kategori, tarih filtreleme, boş sonuç ve Temizle."""
    url, users = events_site
    s1, e1, _ = _future_slot(10, 10)
    s2, e2, _ = _future_slot(12, 14)
    s3, e3, d3 = _future_slot(15, 16)
    s4, e4, _ = _future_slot(18, 10)

    _insert_event(
        app,
        title="İstanbul Yapay Zeka Zirvesi",
        category="Eğitim",
        venue_id=1,
        start_time=s1,
        end_time=e1,
        capacity=80,
        price=150.0,
        status="published",
        organizer_id=users["approved"],
    )
    _insert_event(
        app,
        title="Işık Gösterisi",
        category="Konser",
        venue_id=1,
        start_time=s2,
        end_time=e2,
        capacity=100,
        price=99.5,
        status="published",
        organizer_id=users["approved"],
    )
    _insert_event(
        app,
        title="Veri Bilimi Çalıştayı",
        category="Konferans",
        venue_id=1,
        start_time=s3,
        end_time=e3,
        capacity=60,
        price=0.0,
        status="published",
        organizer_id=users["approved"],
    )
    _insert_event(
        app,
        title="Gizli Taslak Etkinlik",
        category="Eğitim",
        venue_id=1,
        start_time=s4,
        end_time=e4,
        capacity=40,
        price=25.0,
        status="draft",
        organizer_id=users["approved"],
    )

    page.goto(f"{url}/events/")
    cards = page.locator(".event-card")
    expect(cards).to_have_count(3)
    expect(page.get_by_text("Gizli Taslak Etkinlik")).to_have_count(0)
    expect(page.locator(".event-card", has_text="İstanbul Yapay Zeka Zirvesi")).to_contain_text(
        "150 TL"
    )
    expect(page.locator(".event-card", has_text="Işık Gösterisi")).to_contain_text("99.50 TL")
    expect(page.locator(".event-card", has_text="Veri Bilimi Çalıştayı")).to_contain_text(
        "Ücretsiz"
    )

    # Türkçe İ/i eşleşmesi
    page.locator("#search-q").fill("istanbul")
    page.get_by_role("button", name="Ara").click()
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text("İstanbul Yapay Zeka Zirvesi")

    # Türkçe I/ı eşleşmesi (büyük I ve küçük ı her iki yönde)
    page.locator("#search-q").fill("IŞIK")
    page.get_by_role("button", name="Ara").click()
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text("Işık Gösterisi")

    page.locator("#search-q").fill("ışık")
    page.get_by_role("button", name="Ara").click()
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text("Işık Gösterisi")

    # Kategori + tarih birlikte filtreleme
    page.locator("#search-q").fill("")
    page.locator("#search-category").select_option("Konferans")
    page.locator("#search-date").fill(d3)
    page.get_by_role("button", name="Ara").click()
    expect(cards).to_have_count(1)
    expect(cards.first).to_contain_text("Veri Bilimi Çalıştayı")

    # Eşleşmeyen aramada boş sonuç mesajı
    page.locator("#search-q").fill("EslesmeyenEtkinlik999")
    page.get_by_role("button", name="Ara").click()
    expect(cards).to_have_count(0)
    expect(page.get_by_text("Arama kriterlerine uygun etkinlik bulunamadı.")).to_be_visible()

    # Temizle butonu tüm yayınlanmış etkinlikleri geri getirir
    page.get_by_role("link", name="Temizle").click()
    expect(page).to_have_url(f"{url}/events/")
    expect(cards).to_have_count(3)


def test_e2e_event_detail_and_draft_cancelled_privacy(page: Page, app, events_site):
    """PB-07 & BR-2.7: Detay bilgileri, fiyat gösterimi ve yetkisiz 404 gizliliği."""
    url, users = events_site
    s1, e1, _ = _future_slot(10, 10)
    s2, e2, _ = _future_slot(11, 10)
    s3, e3, _ = _future_slot(12, 10)
    s4, e4, _ = _future_slot(13, 10)

    paid_id = _insert_event(
        app,
        title="Ücretli Detay Etkinliği",
        category="Konferans",
        venue_id=1,
        start_time=s1,
        end_time=e1,
        capacity=75,
        price=99.5,
        status="published",
        organizer_id=users["approved"],
    )
    free_id = _insert_event(
        app,
        title="Ücretsiz Detay Etkinliği",
        category="Eğitim",
        venue_id=1,
        start_time=s2,
        end_time=e2,
        capacity=50,
        price=0.0,
        status="published",
        organizer_id=users["approved"],
    )
    draft_id = _insert_event(
        app,
        title="Gizli Taslak Başlık",
        category="Eğitim",
        venue_id=1,
        start_time=s3,
        end_time=e3,
        capacity=40,
        price=10.0,
        status="draft",
        organizer_id=users["approved"],
    )
    cancelled_id = _insert_event(
        app,
        title="Gizli İptal Başlık",
        category="Konser",
        venue_id=1,
        start_time=s4,
        end_time=e4,
        capacity=40,
        price=10.0,
        status="cancelled",
        organizer_id=users["approved"],
    )

    # Anonim kullanıcı yayınlanmış etkinliğin tüm detaylarını görür
    page.goto(f"{url}/events/")
    page.locator(".event-card", has_text="Ücretli Detay Etkinliği").get_by_role(
        "link", name="Detayları Gör"
    ).click()
    expect(page).to_have_url(f"{url}/events/{paid_id}")
    expect(page.get_by_role("heading", level=1)).to_have_text("Ücretli Detay Etkinliği")
    expect(page.locator(".event-detail-card")).to_contain_text("Beyazıt Kültür Merkezi")
    expect(page.locator(".event-detail-card")).to_contain_text("Beyazıt Meydanı No:1, İstanbul")
    expect(page.locator(".event-detail-card")).to_contain_text("120 Kişi")
    expect(page.locator(".event-detail-card")).to_contain_text("75 Kişi")
    expect(page.locator(".event-detail-card")).to_contain_text("99.50 TL")
    expect(page.locator(".badge-published")).to_have_text("Yayında")
    expect(page.get_by_role("button", name="Yayınla")).to_have_count(0)
    expect(page.get_by_role("button", name="Etkinliği İptal Et")).to_have_count(0)

    # Anonim kullanıcı taslak, iptal ve olmayan ID için 404 alır; başlık sızmaz
    for blocked_id, secret_title in [
        (draft_id, "Gizli Taslak Başlık"),
        (cancelled_id, "Gizli İptal Başlık"),
        (99999, "Olmayan"),
    ]:
        res = page.goto(f"{url}/events/{blocked_id}")
        assert res.status == 404
        expect(page.get_by_role("heading", level=1)).to_have_text("Etkinlik bulunamadı")
        expect(page.locator("body")).not_to_contain_text(secret_title)

    # Katılımcı ücretsiz etkinliği görür; taslak ve iptale 404 alır
    _sign_in(page, url, "participant")
    page.goto(f"{url}/events/{free_id}")
    expect(page.locator(".event-detail-card")).to_contain_text("Ücretsiz")
    assert page.goto(f"{url}/events/{draft_id}").status == 404
    assert page.goto(f"{url}/events/{cancelled_id}").status == 404

    # Yönetici taslak ve iptal detayını görür ama Yayınla/İptal aksiyonu sunulmaz
    _sign_in(page, url, "admin")
    assert page.goto(f"{url}/events/{draft_id}").status == 200
    expect(page.locator(".badge-draft")).to_have_text("Taslak")
    expect(page.get_by_role("button", name="Yayınla")).to_have_count(0)

    assert page.goto(f"{url}/events/{cancelled_id}").status == 200
    expect(page.locator(".badge-cancelled")).to_have_text("İptal Edildi")
    expect(page.get_by_role("button", name="Etkinliği İptal Et")).to_have_count(0)


def test_e2e_organizer_create_publish_overlap_and_lead_time(page: Page, app, events_site):
    """PB-08 & PB-04: Taslak oluşturma, yayınlama, saat çakışması (BR-2.4) ve 60 dk (BR-2.5)."""
    url, _ = events_site
    _sign_in(page, url, "approved")

    s_valid, e_valid, _ = _future_slot(10, 10, 2)
    s_overlap, e_overlap, _ = _future_slot(10, 11, 2)

    soon_start = (datetime.now(ISTANBUL_TZ) + timedelta(minutes=30)).replace(
        second=0, microsecond=0
    )
    soon_end = soon_start + timedelta(hours=1)
    s_soon = soon_start.strftime("%Y-%m-%dT%H:%M")
    e_soon = soon_end.strftime("%Y-%m-%dT%H:%M")

    def create_draft(title: str, start_time: str, end_time: str, price: str):
        page.goto(f"{url}/events/create")
        page.get_by_label("Etkinlik Başlığı").fill(title)
        page.get_by_label("Kategori").select_option("Eğitim")
        page.get_by_label("Salon").select_option(value="1")
        page.get_by_label("Başlangıç Tarihi ve Saati").fill(start_time)
        page.get_by_label("Bitiş Tarihi ve Saati").fill(end_time)
        page.get_by_label("Etkinlik Kapasitesi").fill("60")
        page.get_by_label("Bilet Fiyatı (TL)").fill(price)
        page.get_by_role("button", name="Taslak Kaydet").click()
        expect(page).to_have_url(f"{url}/events/")
        expect(page.locator("p[role='alert']")).to_contain_text("Taslak etkinlik kaydedildi.")

    # 1) Geçerli taslak oluştur ve yayınla
    create_draft("İlk Yayınlanan Seminer", s_valid, e_valid, "149.50")
    first_card = page.locator(".event-card", has_text="İlk Yayınlanan Seminer")
    expect(first_card.locator(".badge-draft")).to_have_text("Taslak")
    expect(first_card).to_contain_text("149.50 TL")
    first_card.get_by_role("button", name="Yayınla").click()

    expect(page).to_have_url(f"{url}/events/")
    expect(page.locator("p[role='alert']")).to_contain_text("Etkinlik başarıyla yayınlandı.")
    expect(first_card.locator(".badge-published")).to_have_text("Yayında")
    expect(first_card.get_by_role("button", name="Yayınla")).to_have_count(0)

    # 2) Aynı salonda çakışan ikinci etkinlik taslak olarak kalır, yayınlanamaz (BR-2.4)
    create_draft("Çakışan Seminer", s_overlap, e_overlap, "0")
    overlap_card = page.locator(".event-card", has_text="Çakışan Seminer")
    overlap_card.get_by_role("button", name="Yayınla").click()
    expect(page.locator("p[role='alert']")).to_contain_text(
        "Aynı salonda bu saatlerde yayınlanmış başka bir etkinlik var."
    )

    # 3) Başlangıca 1 saatten az kalan etkinlik yayınlanamaz (BR-2.5)
    create_draft("Yakın Tarihli Seminer", s_soon, e_soon, "50")
    soon_card = page.locator(".event-card", has_text="Yakın Tarihli Seminer")
    soon_card.get_by_role("button", name="Yayınla").click()
    expect(page.locator("p[role='alert']")).to_contain_text(
        "Etkinlik başlangıcına en az 1 saat kala yayınlama yapılabilir."
    )

    with app.app_context():
        statuses = {
            row["title"]: row["status"]
            for row in get_db().execute("SELECT title, status FROM events").fetchall()
        }
    assert statuses == {
        "İlk Yayınlanan Seminer": "published",
        "Çakışan Seminer": "draft",
        "Yakın Tarihli Seminer": "draft",
    }


def test_e2e_organizer_cancel_published_event_with_confirm_dialog(page: Page, app, events_site):
    """BR-2.7: İptal onay penceresi, kırmızı İptal Edildi rozeti, bilet korunması ve gizlenme."""
    url, users = events_site
    s1, e1, _ = _future_slot(14, 15, 2)
    event_id = _insert_event(
        app,
        title="İptal Edilecek Konser",
        category="Konser",
        venue_id=1,
        start_time=s1,
        end_time=e1,
        capacity=100,
        price=200.0,
        status="published",
        organizer_id=users["approved"],
    )
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
            "VALUES (101, ?, ?, 'paid', '2026-12-10T12:00:00')",
            (event_id, users["participant"]),
        )
        db.commit()

    _sign_in(page, url, "approved")
    page.goto(f"{url}/events/{event_id}")
    cancel_btn = page.get_by_role("button", name="Etkinliği İptal Et")
    expect(cancel_btn).to_be_visible()

    # Önce onay penceresini reddet -> etkinlik yayında kalır
    page.once("dialog", lambda dialog: dialog.dismiss())
    cancel_btn.click()
    expect(page).to_have_url(f"{url}/events/{event_id}")
    with app.app_context():
        assert (
            get_db().execute("SELECT status FROM events WHERE id = ?", (event_id,)).fetchone()[0]
            == "published"
        )

    # Onay penceresini kabul et -> etkinlik iptal edilir, kırmızı rozet görünür, bilet korunur
    page.once("dialog", lambda dialog: dialog.accept())
    cancel_btn.click()
    expect(page).to_have_url(f"{url}/events/")
    expect(page.locator("p[role='alert']")).to_contain_text("Etkinlik iptal edildi.")
    cancelled_card = page.locator(".event-card", has_text="İptal Edilecek Konser")
    expect(cancelled_card.locator(".badge-cancelled")).to_have_text("İptal Edildi")

    with app.app_context():
        db = get_db()
        assert (
            db.execute("SELECT status FROM events WHERE id = ?", (event_id,)).fetchone()[0]
            == "cancelled"
        )
        assert db.execute("SELECT status FROM tickets WHERE id = 101").fetchone()[0] == "paid"

    # Anonim kullanıcı iptal edilmiş etkinliği listede göremez ve detayda 404 alır
    page.context.clear_cookies()
    page.goto(f"{url}/events/")
    expect(page.get_by_text("İptal Edilecek Konser")).to_have_count(0)
    assert page.goto(f"{url}/events/{event_id}").status == 404


def test_e2e_admin_creates_venue_and_unauthorized_gets_html_error(page: Page, app, events_site):
    """BR-2.1 & PR #151: Admin salon ekleme, duplike reddi ve yetkisiz 401/403 HTML ekranı."""
    url, _ = events_site

    # Anonim kullanıcı -> 401 HTML hata ekranı
    anon_res = page.goto(f"{url}/events/venues/create")
    assert anon_res.status == 401
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "Bu sayfaya erişim yetkiniz bulunmuyor"
    )
    expect(page.get_by_role("link", name="Etkinlikler Listesine Dön")).to_be_visible()
    expect(page.get_by_role("link", name="Giriş Yap")).to_be_visible()

    # Organizatör -> salonda buton görmez, doğrudan URL'de 403 HTML alır
    _sign_in(page, url, "approved")
    page.goto(f"{url}/events/venues")
    expect(page.get_by_role("link", name="+ Yeni Salon Ekle")).to_have_count(0)
    org_res = page.goto(f"{url}/events/venues/create")
    assert org_res.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "Bu sayfaya erişim yetkiniz bulunmuyor"
    )

    # Admin -> yeni salon oluşturur ve listede görür
    _sign_in(page, url, "admin")
    page.goto(f"{url}/events/venues")
    page.get_by_role("link", name="+ Yeni Salon Ekle").click()
    expect(page).to_have_url(re.compile(r"/events/venues/create/?$"))

    page.get_by_label("Salon Adı").fill("Yeni E2E Konferans Salonu")
    page.get_by_label("Adres").fill("Fatih, İstanbul")
    page.get_by_label("Kapasite").fill("300")
    page.get_by_role("button", name="Salonu Kaydet").click()

    expect(page).to_have_url(f"{url}/events/venues")
    expect(page.locator("p[role='alert']")).to_have_text("Salon başarıyla kaydedildi.")
    expect(page.get_by_text("Yeni E2E Konferans Salonu")).to_be_visible()
    expect(page.get_by_text("300 Kişi")).to_be_visible()

    # Aynı isimle ikinci salon reddedilir
    page.goto(f"{url}/events/venues/create")
    page.get_by_label("Salon Adı").fill("Yeni E2E Konferans Salonu")
    page.get_by_label("Adres").fill("Başka Adres")
    page.get_by_label("Kapasite").fill("150")
    page.get_by_role("button", name="Salonu Kaydet").click()

    expect(page).to_have_url(re.compile(r"/events/venues/create/?$"))
    expect(page.locator("p[role='alert']")).to_have_text("Bu isimde bir salon zaten mevcut.")


def test_e2e_unapproved_organizer_blocked_from_create_and_publish_button(
    page: Page, app, events_site
):
    """BR-1.5 & PR #151: Onaysız organizatörde oluşturma 403 HTML ve Yayınla gizli."""
    url, users = events_site
    s1, e1, _ = _future_slot(16, 10, 2)
    draft_id = _insert_event(
        app,
        title="Onaysız Organizatör Taslağı",
        category="Eğitim",
        venue_id=1,
        start_time=s1,
        end_time=e1,
        capacity=30,
        price=0.0,
        status="draft",
        organizer_id=users["pending"],
    )

    _sign_in(page, url, "pending")
    page.goto(f"{url}/events/")
    expect(page.get_by_role("link", name="+ Yeni Etkinlik Oluştur")).to_have_count(0)
    card = page.locator(".event-card", has_text="Onaysız Organizatör Taslağı")
    expect(card).to_be_visible()
    expect(card.get_by_role("button", name="Yayınla")).to_have_count(0)

    page.goto(f"{url}/events/{draft_id}")
    expect(page.get_by_role("button", name="Yayınla")).to_have_count(0)

    create_res = page.goto(f"{url}/events/create")
    assert create_res.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text(
        "Bu sayfaya erişim yetkiniz bulunmuyor"
    )


def test_e2e_br27_delete_unlinked_event_and_block_ticketed_event(page: Page, app, events_site):
    """BR-2.7: Biletsiz etkinlik onay penceresiyle silinir; biletli etkinlik silinemez."""
    url, users = events_site
    s1, e1, _ = _future_slot(20, 10, 2)
    s2, e2, _ = _future_slot(21, 14, 2)

    draft_id = _insert_event(
        app,
        title="Silinecek Biletsiz Taslak",
        category="Eğitim",
        venue_id=1,
        start_time=s1,
        end_time=e1,
        capacity=50,
        price=0.0,
        status="draft",
        organizer_id=users["approved"],
    )
    ticketed_id = _insert_event(
        app,
        title="Biletli Korunacak Konser",
        category="Konser",
        venue_id=1,
        start_time=s2,
        end_time=e2,
        capacity=100,
        price=150.0,
        status="published",
        organizer_id=users["approved"],
    )
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
            "VALUES (202, ?, ?, 'paid', '2026-12-17T10:00:00')",
            (ticketed_id, users["participant"]),
        )
        db.commit()

    _sign_in(page, url, "approved")

    # 1) Biletsiz taslak: önce onay penceresini reddet -> kayıt korunur
    page.goto(f"{url}/events/{draft_id}")
    delete_btn = page.get_by_role("button", name="Etkinliği Sil")
    expect(delete_btn).to_be_visible()
    page.once("dialog", lambda dialog: dialog.dismiss())
    delete_btn.click()
    expect(page).to_have_url(f"{url}/events/{draft_id}")
    with app.app_context():
        assert get_db().execute("SELECT 1 FROM events WHERE id = ?", (draft_id,)).fetchone()

    # 2) Onay penceresini kabul et -> etkinlik silinir ve listeden kalkar
    page.once("dialog", lambda dialog: dialog.accept())
    delete_btn.click()
    expect(page).to_have_url(f"{url}/events/")
    expect(page.locator("p[role='alert']")).to_contain_text("Etkinlik başarıyla silindi.")
    expect(page.get_by_text("Silinecek Biletsiz Taslak")).to_have_count(0)
    with app.app_context():
        assert (
            get_db().execute("SELECT 1 FROM events WHERE id = ?", (draft_id,)).fetchone() is None
        )

    # 3) Biletli yayınlanmış etkinlik: Etkinliği Sil gizli, Etkinliği İptal Et görünür
    page.goto(f"{url}/events/{ticketed_id}")
    expect(page.get_by_role("button", name="Etkinliği Sil")).to_have_count(0)
    expect(page.get_by_role("button", name="Etkinliği İptal Et")).to_be_visible()

    # Doğrudan POST /delete denemesi 409 ile reddedilir; etkinlik ve bilet korunur
    delete_api_res = page.request.post(
        f"{url}/events/{ticketed_id}/delete",
        headers={"Accept": "application/json"},
    )
    assert delete_api_res.status == 409
    with app.app_context():
        db = get_db()
        assert (
            db.execute("SELECT status FROM events WHERE id = ?", (ticketed_id,)).fetchone()[0]
            == "published"
        )
        assert db.execute("SELECT status FROM tickets WHERE id = 202").fetchone()[0] == "paid"
