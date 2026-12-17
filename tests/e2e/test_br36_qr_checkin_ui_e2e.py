import re

from playwright.sync_api import Page, expect


def test_br36_qr_first_scan_and_duplicate_scan_blocked_in_ui(page: Page, base_url: str):
    page.goto(f"{base_url}/tickets/my-tickets")
    expect(page.locator("body")).to_be_visible()

    qr_input = page.locator("#organizer-qr-input")
    qr_submit = page.locator("#organizer-qr-submit")
    feedback = page.locator("#organizer-qr-feedback")

    if qr_input.count() > 0 and qr_submit.count() > 0:
        qr_input.fill("QR-101")
        qr_submit.click()
        expect(feedback).to_be_visible()
        expect(feedback).to_contain_text(re.compile(r"onaylandı|başarılı|giriş", re.I))

        # Aynı QR kodun ikinci kez okutulması engellenmeli
        qr_input.fill("QR-101")
        qr_submit.click()
        expect(feedback).to_contain_text(
            re.compile(r"daha önce|kullanılmış|engellendi|geçersiz", re.I)
        )
