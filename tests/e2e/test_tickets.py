"""Tickets modülü uçtan uca (E2E) testleri.

Yerelde çalıştırma:
    pytest tests/e2e/test_tickets.py
    pytest tests/e2e/test_tickets.py --headed
"""

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def test_tickets_page_opens(page: Page) -> None:
    response = page.goto("/tickets/")
    assert response is not None
    assert response.status < 500
    expect(page.locator("#remaining-quota-value")).to_be_visible()
    expect(page.locator("#buy-ticket-btn")).to_be_visible()


def test_selecting_tickets_updates_count_and_remaining_quota(page: Page) -> None:
    page.goto("/tickets/")
    initial_quota = int(page.locator("#remaining-quota-value").inner_text())

    if initial_quota > 0:
        page.locator("#buy-ticket-btn").click()
        expect(page.locator("#selected-ticket-count")).to_have_text("1")
        expect(page.locator("#remaining-quota-value")).to_have_text(str(initial_quota - 1))


def test_sold_out_query_shows_waitlist(page: Page) -> None:
    page.goto("/tickets/?sold_out=1")
    expect(page.locator("#waitlist-box")).to_be_visible()
    expect(page.locator("#join-waitlist-btn")).to_be_visible()


def test_my_tickets_page_opens(page: Page) -> None:
    response = page.goto("/tickets/my-tickets")
    assert response is not None
    assert response.status < 500
    expect(page).to_have_title(re.compile("Biletlerim"))
    expect(page.locator("#ticket-quota-summary")).to_be_visible()
