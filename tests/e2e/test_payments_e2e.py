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
    page.get_by_label("Son Kullanma (AA/YY)").fill("1228")
    page.get_by_label("CVV").fill("123")


def test_payment_page_without_seats_shows_warning(page: Page):
    """Koltuk seçilmeden /payments/ açıldığında uyarı gösterilir ve form gizlenir."""
    page.goto("/payments/")
    expect(page).to_have_title(re.compile("Ödeme"))
    expect(page.locator("#no-seats-warning")).to_be_visible()
    expect(page.locator("#no-seats-warning")).to_contain_text("Koltuk Seçilmedi!")
    expect(page.locator("#payment-content")).to_be_hidden()


def test_payment_page_displays_selected_seats_and_total(page: Page):
    """Seçili koltuklar sipariş özetinde listelenir ve toplam tutar hesaplanır."""
    page.goto("/payments/?seats=P1,P2")
    expect(page.locator("#no-seats-warning")).to_be_hidden()
    expect(page.locator("#payment-content")).to_be_visible()
    expect(page.locator("#seat-list")).to_contain_text("Koltuk P1")
    expect(page.locator("#seat-list")).to_contain_text("Koltuk P2")
    expect(page.locator("#total-amount")).to_have_text("300 TL")


def test_payment_form_validation_rejects_empty_fields(page: Page):
    """Kart bilgileri boş bırakılarak ödeme gönderildiğinde istemci doğrulaması engeller."""
    page.goto("/payments/?seats=P3")
    page.get_by_role("button", name="Ödemeyi Tamamla").click()

    expect(page.locator("#card-name")).to_have_class(re.compile(r"\bis-invalid\b"))
    expect(page.locator("#card-number")).to_have_class(re.compile(r"\bis-invalid\b"))
    expect(page.locator("#payment-success-card")).to_be_hidden()


def test_payment_insufficient_funds_card_shows_error_br_4_3(page: Page):  # BR-4.3
    """BR-4.3: 0000 ile biten test kartında 'Yetersiz bakiye' uyarısı gösterilir."""
    page.goto("/payments/?seats=P4")
    _fill_card_form(page, "4242424242420000")
    page.get_by_role("button", name="Ödemeyi Tamamla").click()

    expect(page.locator("#alert-container")).to_contain_text("Yetersiz bakiye")
    expect(page.locator("#payment-success-card")).to_be_hidden()
    expect(page.locator("#payment-content")).to_be_visible()


def test_payment_valid_card_completes_purchase_and_shows_ticket(page: Page):  # BR-4.3
    """Geçerli test kartı (4242) ile ödeme tamamlanır ve bilet özeti ekranı açılır."""
    page.goto("/payments/?seats=P5,P6")
    _fill_card_form(page, "4242424242424242")
    page.get_by_role("button", name="Ödemeyi Tamamla").click()

    success_card = page.locator("#payment-success-card")
    expect(success_card).to_be_visible()
    expect(success_card).to_contain_text("Ödemeniz Başarıyla Tamamlandı!")
    expect(page.locator("#success-ticket-id")).to_have_text(re.compile(r"^T\d{5}$"))
    expect(page.locator("#success-seats")).to_have_text("P5, P6")
    expect(page.locator("#success-amount")).to_have_text("300 TL")
    expect(page.get_by_role("link", name="Biletlerime Git")).to_be_visible()
