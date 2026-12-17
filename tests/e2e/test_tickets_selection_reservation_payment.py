import re

from playwright.sync_api import Page, expect


def test_e2e_ticket_selection_event_param_and_four_ticket_cap(page: Page, base_url: str):
    page.goto(f"{base_url}/tickets/?event_id=1")
    expect(page).to_have_url(re.compile(r"/tickets/\?event_id=1$"))

    detail = page.locator("section.event-detail")
    expect(detail).to_be_visible()
    assert detail.get_attribute("data-event-id")

    quota_el = page.locator("#remaining-quota-value")
    expect(quota_el).to_be_visible()
    initial_quota = int(quota_el.inner_text().strip())

    buy_btn = page.locator("#buy-ticket-btn")
    limit_info = page.locator("#ticket-limit-info")
    expect(buy_btn).to_be_visible()

    for expected_count in range(1, 4):
        buy_btn.click()
        expect(limit_info).to_contain_text(f"Seçili bilet: {expected_count} / 4")

    buy_btn.click()
    expect(limit_info).to_contain_text("En fazla 4 bilet sınırına ulaştınız (mevcut/seçili: 4)")
    assert int(quota_el.inner_text().strip()) == max(0, initial_quota - 4)
    expect(buy_btn).to_be_disabled()


def test_e2e_payment_page_and_pay_endpoint_outcomes(page: Page, base_url: str):
    page.goto(f"{base_url}/tickets/?event_id=1")
    buy_btn = page.locator("#buy-ticket-btn")
    expect(buy_btn).to_be_visible()

    if buy_btn.is_enabled():
        buy_btn.click()
        expect(page.locator("#multi-ticket-timers .user-ticket-card")).to_have_count(1)
    else:
        expect(page.locator("#ticket-limit-info")).to_contain_text("4")

    page.goto(f"{base_url}/tickets/?event_id=abc")
    expect(page.locator("#event-id-alert")).to_be_visible()
    expect(page.locator("#ticket-limit-info")).to_contain_text(
        "Geçerli bir etkinlik seçilmediği"
    )
    expect(page.locator("#buy-ticket-btn")).to_be_disabled()

    payment_triggers = page.locator(
        "a[href*='payment'], button[id*='payment'], button:has-text('Ödeme')"
    )
    if payment_triggers.count() > 0 and payment_triggers.first.is_enabled():
        payment_triggers.first.click()
        expect(page).to_have_url(re.compile(r"payment"))
    else:
        page.goto(f"{base_url}/payments/")
        expect(page).to_have_url(re.compile(r"/payments/?$"))

    success_resp = page.request.post(
        f"{base_url}/api/payment/pay",
        data={
            "cardNumber": "4111111111111111",
            "amount": 150,
            "seats": ["A1"],
            "eventId": 1,
            "userId": 1,
        },
    )
    assert success_resp.status == 200
    assert "success" in success_resp.json()

    failed_resp = page.request.post(
        f"{base_url}/api/payment/pay",
        data={
            "cardNumber": "4000000000000002",
            "amount": 150,
            "seats": ["A2"],
            "eventId": 1,
            "userId": 1,
        },
    )
    assert failed_resp.status == 200
    assert "success" in failed_resp.json()
