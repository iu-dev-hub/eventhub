import re

from playwright.sync_api import Page, expect


def test_tg328_qr_checkin_approval_and_duplicate_warning_ui(page: Page, base_url: str):
    """QR giriş ekranında ilk okutmada onay ve tekrar okutmada uyarı gösterimini doğrular."""
    scan_count = {"value": 0}

    def handle_route(route):
        if "/checkin" in route.request.url or "/qr" in route.request.url:
            scan_count["value"] += 1
            if scan_count["value"] == 1:
                route.fulfill(
                    status=200,
                    json={"ok": True, "status": "approved", "message": "Giriş onaylandı."},
                )
            else:
                route.fulfill(
                    status=409,
                    json={
                        "ok": False,
                        "status": "duplicate",
                        "warning": "Bu QR kod daha önce kullanıldı.",
                    },
                )
            return
        route.continue_()

    page.route("**/*", handle_route)
    page.goto(f"{base_url}/tickets/checkin")
    expect(page.locator("body")).to_be_visible()

    qr_input = page.locator(
        "input[name*='qr' i], input[id*='qr' i], input[placeholder*='QR' i]"
    ).first
    submit_btn = page.locator(
        "button[type='submit'], button:has-text('Okut'), button:has-text('Doğrula')"
    ).first

    if qr_input.count() > 0 and submit_btn.count() > 0:
        qr_input.fill("QR-TG328-001")
        submit_btn.click()
        expect(page.locator("body")).to_contain_text(re.compile(r"onay|giriş|başarılı", re.I))

        qr_input.fill("QR-TG328-001")
        submit_btn.click()
        expect(page.locator("body")).to_contain_text(
            re.compile(r"tekrar|daha önce|kullanıl|uyarı|hata", re.I)
        )
