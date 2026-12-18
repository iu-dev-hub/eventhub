"""Payments modülü uçtan uca (E2E) Playwright testleri (TG-281).

Yerelde çalıştırma:
    pytest tests/e2e/test_payments_e2e.py
    pytest tests/e2e/test_payments_e2e.py --headed
"""

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e


def _fill_card_form(page: Page, card_number: str):
    page.get_by_label("Kart Sahibi").fill("Mısra Can")
    page.get_by_label("Kart Numarası").fill(card_number)
    page.get_by_label("Son Kullanma Tarihi").fill("12/28")
    page.get_by_label("CVV").fill("123")


def test_payment_page_without_seats_shows_warning(page: Page):
    """Koltuk seçilmeden /payments/ açıldığında uyarı gösterilir ve form gizlenir."""
    page.goto("/payments/")
    expect(page).to_have_title(re.compile("Ödeme"))
    expect(page.locator("#no-seats-warning")).to_be_visible()
    expect(page.locator("#no-seats-warning")).to_contain_text("Koltuk Seçilmedi!")
    expect(page.locator("#payment-content")).to_be_hidden()


def test_payment_page_displays_selected_seats_and_total(organizer_page: Page):
    """Seçili koltuklar sipariş özetinde listelenir ve toplam tutar hesaplanır."""
    event_id = _create_published_event(organizer_page, day=12)
    organizer_page.goto(f"/payments/?event_id={event_id}&seats=P1,P2")
    expect(organizer_page.locator("#no-seats-warning")).to_be_hidden()
    expect(organizer_page.locator("#payment-content")).to_be_visible()
    expect(organizer_page.locator("#seat-list")).to_contain_text("Koltuk P1")
    expect(organizer_page.locator("#seat-list")).to_contain_text("Koltuk P2")
    expect(organizer_page.locator("#total-amount")).to_have_text("300 TL")


def test_payment_form_validation_rejects_empty_fields(page: Page):
    """Kart bilgileri boş bırakıldığında gönder butonu devre dışı kalır ve doğrulama engeller."""
    page.goto("/payments/?seats=P3")
    expect(page.locator("#submit-btn")).to_be_disabled()
    page.locator("#card-name").focus()
    page.locator("#card-name").blur()
    page.locator("#card-number").focus()
    page.locator("#card-number").blur()

    expect(page.locator("#card-name")).to_have_class(re.compile(r"\bis-invalid\b"))
    expect(page.locator("#card-number")).to_have_class(re.compile(r"\bis-invalid\b"))
    expect(page.locator("#payment-success-card")).to_be_hidden()


def _create_published_event(organizer_page: Page, day: int = 10) -> int:
    """Ödeme E2E testleri için yayında bir etkinlik oluşturur ve kimliğini döner."""
    create_resp = organizer_page.context.request.post(
        "/events/create",
        form={
            "title": f"E2E Ödeme Etkinliği {day}",
            "category": "Konferans",
            "venue_id": "1",
            "start_time": f"2027-05-{day:02d}T10:00",
            "end_time": f"2027-05-{day:02d}T12:00",
            "capacity": "50",
            "price": "150",
        },
    )
    assert create_resp.ok
    match = re.search(r"Etkinlik No:\s*(\d+)", create_resp.text())
    assert match is not None
    event_id = int(match.group(1))
    pub_resp = organizer_page.context.request.post(f"/events/{event_id}/publish")
    assert pub_resp.ok
    return event_id


def test_payment_insufficient_funds_card_shows_error_br_4_3(organizer_page: Page):  # BR-4.3
    """BR-4.3: 0000 ile biten test kartında 'Yetersiz bakiye' uyarısı gösterilir."""
    event_id = _create_published_event(organizer_page)
    organizer_page.goto(f"/payments/?event_id={event_id}&seats=P4")
    _fill_card_form(organizer_page, "4242424242420000")
    organizer_page.get_by_role("button", name="Ödemeyi Tamamla").click()

    expect(organizer_page.locator("#alert-container")).to_contain_text("Yetersiz bakiye")
    expect(organizer_page.locator("#payment-success-card")).to_be_hidden()
    expect(organizer_page.locator("#payment-content")).to_be_visible()


def test_payment_valid_card_completes_purchase_and_shows_ticket(organizer_page: Page):  # BR-4.3
    """Geçerli test kartı (4242) ile ödeme tamamlanır ve bilet özeti ekranı açılır."""
    event_id = _create_published_event(organizer_page, day=11)
    organizer_page.goto(f"/payments/?event_id={event_id}&seats=P5,P6")
    _fill_card_form(organizer_page, "4242424242424242")
    organizer_page.get_by_role("button", name="Ödemeyi Tamamla").click()

    success_card = organizer_page.locator("#payment-success-card")
    expect(success_card).to_be_visible()
    expect(success_card).to_contain_text("Ödemeniz Başarıyla Tamamlandı!")
    expect(organizer_page.locator("#success-ticket-id")).to_have_text(re.compile(r"^T\d{5}$"))
    expect(organizer_page.locator("#success-seats")).to_have_text("P5, P6")
    expect(organizer_page.locator("#success-amount")).to_have_text("300 TL")
    expect(organizer_page.get_by_role("link", name="Biletlerime Git")).to_be_visible()
