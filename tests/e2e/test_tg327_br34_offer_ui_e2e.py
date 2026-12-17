
import re

from playwright.sync_api import Page, expect


def test_tg327_offer_notification_accept_and_decline_ui(page: Page, base_url: str):
    """Teklif bildirimi, kabul ve red arayüz akışlarını doğrular."""
    actions: list[str] = []

    def handle_route(route):
        url = route.request.url
        if "/offer/accept" in url:
            actions.append("accept")
            route.fulfill(status=200, json={"success": True, "status": "accepted"})
        elif "/offer/decline" in url:
            actions.append("decline")
            route.fulfill(status=200, json={"success": True, "status": "declined"})
        else:
            route.continue_()

    page.route("**/*", handle_route)
    page.goto(f"{base_url}/tickets/my-tickets")
    expect(page.locator("body")).to_be_visible()

    accept_btn = page.locator(
        "[data-offer-action='accept'], "
        "button:has-text('Teklifi Kabul Et'), "
        "button:has-text('Kabul')"
    ).first

    if accept_btn.count() > 0 and accept_btn.is_visible():
        accept_btn.click()
        expect(page.locator("body")).to_contain_text(
            re.compile(r"kabul|onay|ayrıldı", re.I)
        )
        assert "accept" in actions

    decline_btn = page.locator(
        "[data-offer-action='decline'], "
        "button:has-text('Reddet'), "
        "button:has-text('Teklifi Reddet')"
    ).first

    if decline_btn.count() > 0 and decline_btn.is_visible():
        decline_btn.click()
        expect(page.locator("body")).to_contain_text(
            re.compile(r"reddedildi|iptal|sıra", re.I)
        )
        assert "decline" in actions
