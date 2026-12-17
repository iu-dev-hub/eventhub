"""Adım 7: Uçtan uca MVP sistem testi (kayıt -> giriş -> arama -> bilet -> ödeme -> QR)."""

import re

from playwright.sync_api import Page, expect


def _create_mvp_event(organizer_page: Page) -> int:
    """MVP akışı için 14+ gün ileri tarihli yayında bir etkinlik oluşturur."""
    create_resp = organizer_page.context.request.post(
        "/events/create",
        form={
            "title": "MVP Final Zirvesi",
            "category": "Teknoloji",
            "venue_id": "1",
            "start_time": "2027-07-15T10:00",
            "end_time": "2027-07-15T12:00",
            "capacity": "80",
            "price": "200",
        },
    )
    assert create_resp.ok
    match = re.search(r"Etkinlik No:\s*(\d+)", create_resp.text())
    assert match is not None
    event_id = int(match.group(1))
    pub_resp = organizer_page.context.request.post(f"/events/{event_id}/publish")
    assert pub_resp.ok
    return event_id


def test_full_mvp_user_journey(page: Page, organizer_page: Page, base_url: str):
    """Kayıt -> giriş -> etkinlik arama -> bilet seçimi -> ödeme -> QR giriş akışını doğrular."""
    event_id = _create_mvp_event(organizer_page)

    # 1. Öğrenci kullanıcı kayıt olur ve giriş yapar
    reg_resp = page.context.request.post(
        f"{base_url}/accounts/register",
        data={
            "email": "mvp-student@example.com",
            "password": "Password123",
            "first_name": "MVP",
            "last_name": "Ogrenci",
            "is_student": True,
            "student_number": "20269999",
        },
    )
    assert reg_resp.status in (200, 201)

    login_resp = page.context.request.post(
        f"{base_url}/accounts/login",
        data={"email": "mvp-student@example.com", "password": "Password123"},
    )
    assert login_resp.ok

    # 2. Etkinlik arama ve "Bilet Al" bağlantısı ile Tickets sayfasına geçiş
    page.goto(f"{base_url}/events/?q=MVP+Final+Zirvesi")
    expect(page.locator("body")).to_contain_text("MVP Final Zirvesi")
    page.locator(f"a[href='/events/{event_id}']").first.click()
    expect(page).to_have_url(re.compile(rf"/events/{event_id}$"))

    page.get_by_role("link", name="Bilet Al").click()
    expect(page).to_have_url(re.compile(rf"/tickets/.*{event_id}"))
    expect(page.locator("h1")).to_contain_text("MVP Final Zirvesi")
    expect(page.locator("#ticket-limit-info")).to_contain_text("En fazla 2 bilet")

    # 3. Bilet seçimi (1 / 2)
    page.locator("#buy-ticket-btn").click()
    expect(page.locator("#ticket-limit-info")).to_contain_text("Seçili bilet: 1 / 2")

    # 4. Ödeme akışı
    page.goto(f"{base_url}/payments/?event_id={event_id}&seats=MVP1")
    page.get_by_label("Kart Sahibi").fill("MVP Ogrenci")
    page.get_by_label("Kart Numarası").fill("4242424242424242")
    page.get_by_label("Son Kullanma Tarihi").fill("12/28")
    page.get_by_label("CVV").fill("123")
    page.get_by_role("button", name="Ödemeyi Tamamla").click()

    success_card = page.locator("#payment-success-card")
    expect(success_card).to_be_visible()
    ticket_code = page.locator("#success-ticket-id").inner_text().strip()
    assert re.match(r"^T\d{5}$", ticket_code)

    # 5. QR ile giriş doğrulaması: ilk okutma -> used, ikinci okutma -> 409
    qr_ok = page.context.request.post(
        f"{base_url}/tickets/checkin",
        data={"qr_code": ticket_code},
    )
    assert qr_ok.status == 200
    assert qr_ok.json()["ticket"]["status"] == "used"

    qr_reuse = page.context.request.post(
        f"{base_url}/tickets/checkin",
        data={"qr_code": ticket_code},
    )
    assert qr_reuse.status == 409
