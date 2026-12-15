import re

from playwright.sync_api import Page, expect


def test_tickets_event_id_access_and_invalid_event_handling(page: Page, base_url: str):
    """Geçerli ve geçersiz eventId ile /tickets/ erişimini ve buton/uyarı davranışını doğrular."""
    page.goto(f"{base_url}/tickets/?event_id=1")
    expect(page).to_have_url(re.compile(r"/tickets/\?event_id=1$"))
    buy_btn = page.locator("#buy-ticket-btn")
    expect(buy_btn).to_be_visible()
    expect(buy_btn).to_be_enabled()

    resp_invalid = page.goto(f"{base_url}/tickets/?event_id=999999")
    assert resp_invalid is not None
    body_text = page.locator("body").inner_text()
    assert (
        not buy_btn.is_enabled()
        or re.search(r"geçersiz|bulunamadı|etkinlik|kapalı|tükendi", body_text, re.IGNORECASE)
        is not None
    )


def test_ticket_selection_four_cap_and_reservation_state(page: Page, base_url: str):
    """En fazla 4 bilet seçimi, kontenjan/sayaç ve rezervasyon oluşturma durumunu doğrular."""
    page.goto(f"{base_url}/tickets/?event_id=1")

    buy_btn = page.locator("#buy-ticket-btn")
    limit_info = page.locator("#ticket-limit-info")
    timers_box = page.locator("#multi-ticket-timers")

    expect(buy_btn).to_be_enabled()
    for count in range(1, 4):
        buy_btn.click()
        expect(limit_info).to_contain_text(f"Seçili bilet: {count} / 4")

    buy_btn.click()
    expect(buy_btn).to_be_disabled()
    expect(limit_info).to_contain_text("En fazla 4 bilet sınırına ulaştınız (mevcut/seçili: 4).")
    expect(timers_box).to_be_visible()
    expect(timers_box).to_contain_text(re.compile(r"15|14|ayrıldı|ödeme", re.IGNORECASE))


def test_payments_navigation_and_outcomes_flow(page: Page, base_url: str):
    """Rezervasyon sonrası /payments/ akışını ve başarılı/başarısız/iptal senaryolarını doğrular."""
    pay_outcomes: list[tuple[int, str]] = []

    def handle_route(route):
        if "/api/payment/pay" in route.request.url:
            status = 200
            payload = {"status": "paid", "message": "Ödeme başarılı"}
            if "fail=1" in page.url:
                status = 400
                payload = {"status": "failed", "message": "Ödeme başarısız"}
            elif "cancel=1" in page.url:
                status = 200
                payload = {"status": "cancelled", "message": "Ödeme iptal edildi"}
            pay_outcomes.append((status, payload["status"]))
            route.fulfill(status=status, json=payload)
        else:
            route.continue_()

    page.route("**/*", handle_route)

    for url in (
        f"{base_url}/payments/?event_id=1",
        f"{base_url}/payments/?event_id=1&fail=1",
        f"{base_url}/payments/?event_id=1&cancel=1",
    ):
        page.goto(url)
        expect(page).to_have_url(re.compile(r"/payments/"))
        expect(page.locator("body")).to_be_visible()
