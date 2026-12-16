import re

from playwright.sync_api import Page, expect


def test_tickets_page_purchase_selection_and_limit_flow(page: Page, base_url: str):
    """Bilet alma/ayırma, kontenjan düşümü ve 4 bilet üst sınırını E2E doğrular."""
    page.goto(f"{base_url}/tickets/?event_id=1")
    expect(page).to_have_url(re.compile(r"/tickets/\?event_id=1$"))

    buy_btn = page.locator("#buy-ticket-btn")
    limit_info = page.locator("#ticket-limit-info")

    expect(buy_btn).to_be_visible()
    buy_btn.click()

    expect(limit_info).to_contain_text("Seçili bilet: 1 / 4")
    expect(page.locator("#multi-ticket-timers .user-ticket-card")).to_have_count(1)
    expect(page.locator("#multi-ticket-timers")).to_contain_text("Ayrıldı (ödeme bekleniyor)")

    # Üst sınır olan 4 bilete ulaşıldığında buton devre dışı kalmalı
    buy_btn.click()
    buy_btn.click()
    buy_btn.click()
    expect(buy_btn).to_be_disabled()
    expect(limit_info).to_contain_text("4 bilet sınırına ulaştınız")


def test_tickets_page_sold_out_waitlist_flow(page: Page, base_url: str):
    """Kontenjan doluyken bekleme listesi panelini ve katılım akışını E2E test eder."""
    page.goto(f"{base_url}/tickets/?sold_out=1")

    waitlist_box = page.locator("#waitlist-box")
    join_btn = page.locator("#join-waitlist-btn")
    feedback = page.locator("#waitlist-feedback")

    expect(waitlist_box).to_be_visible()
    expect(join_btn).to_be_visible()
    join_btn.click()
    expect(feedback).to_contain_text(re.compile(r"bekleme listesi", re.IGNORECASE))


def test_my_tickets_page_renders_for_attendee(page: Page, base_url: str):
    """Kullanıcının biletlerim ekranının E2E açılışını doğrular."""
    response = page.goto(f"{base_url}/tickets/my-tickets")
    assert response is not None and response.ok
    expect(page.get_by_role("heading", level=1)).to_be_visible()

def test_organizer_qr_checkin_first_scan_and_duplicate_warning(page: Page, base_url: str):
    """Ilk QR okutmada onay, tekrar okutmada 'Bu bilet daha once kullanilmistir' uyarisi verir."""
    response = page.goto(f"{base_url}/tickets/my-tickets")
    assert response is not None and response.ok

    qr_input = page.locator("#organizer-qr-input")
    qr_submit = page.locator("#organizer-qr-submit")
    feedback = page.locator("#organizer-qr-feedback")

    expect(qr_input).to_be_visible()
    expect(qr_submit).to_be_visible()

    qr_input.fill("QR-101")
    qr_submit.click()
    expect(feedback).to_be_visible()
    expect(feedback).to_contain_text(re.compile(r"onayland", re.IGNORECASE))

    qr_input.fill("QR-101")
    qr_submit.click()
    expect(feedback).to_be_visible()
    expect(feedback).to_contain_text("Bu bilet daha ?nce kullan?lm??t?r")
