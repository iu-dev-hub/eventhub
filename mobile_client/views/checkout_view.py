"""Ticket category/quantity selection, payment form, and confirmation views (TG-239)."""

from datetime import datetime
from typing import Callable, List, Optional

import flet as ft

from mobile_client.components.navbar import BottomNavBar
from mobile_client.core.constants import MAX_TICKETS_PER_EVENT
from mobile_client.core.routes import (
    ROUTE_EVENTS,
    ROUTE_PAYMENT,
    ROUTE_PAYMENT_SUCCESS,
    index_for_route,
)
from mobile_client.core.theme import DEFAULT_THEME
from mobile_client.services.checkout_service import (
    CheckoutResult,
    CheckoutService,
    TicketCategoryOption,
)
from mobile_client.services.participation_service import ReservationResult


def _safe_update(control: ft.Control) -> None:
    try:
        if control.page is not None:
            control.update()
    except (RuntimeError, AttributeError):
        pass


def build_checkout_payment_view(
    event_id: int = 1,
    reservation: Optional[ReservationResult] = None,
    checkout_service: Optional[CheckoutService] = None,
    on_nav_change: Optional[Callable[[int], None]] = None,
    on_back: Optional[Callable[[], None]] = None,
    on_checkout_success: Optional[Callable[[CheckoutResult], None]] = None,
    user_id: Optional[int] = None,
    is_student: bool = False,
    now: Optional[datetime] = None,
    persist: bool = True,
    theme=DEFAULT_THEME,
) -> ft.View:
    """Bilet kategorisi, adet seçimi, anlık tutar hesabı ve ödeme formu (TG-239)."""
    service = checkout_service or CheckoutService()
    categories: List[TicketCategoryOption] = service.get_ticket_categories(event_id)
    initial_seats = list(reservation.reserved_seats) if reservation else []
    initial_qty = max(1, min(len(initial_seats) or 1, MAX_TICKETS_PER_EVENT))

    state = {
        "category_code": categories[0].code if categories else "standard",
        "quantity": initial_qty,
    }

    category_row = ft.Row(spacing=8, scroll=ft.ScrollMode.AUTO)
    qty_text = ft.Text(
        str(state["quantity"]),
        size=16,
        weight=ft.FontWeight.BOLD,
        color=theme.colors.text_primary,
    )
    summary_total_text = ft.Text(
        "",
        size=16,
        weight=ft.FontWeight.BOLD,
        color=theme.colors.primary,
    )
    discount_info_text = ft.Text("", size=12, color=theme.colors.success)
    feedback_text = ft.Text("", size=13, weight=ft.FontWeight.W_500)

    card_holder_field = ft.TextField(
        label="Kart Üzerindeki Ad Soyad",
        hint_text="Örn: Ahmet Yılmaz",
        bgcolor=theme.colors.background,
        border_radius=8,
    )
    card_number_field = ft.TextField(
        label="Kart Numarası (16 Hane)",
        hint_text="1111222233334444",
        max_length=19,
        bgcolor=theme.colors.background,
        border_radius=8,
    )
    card_expiry_field = ft.TextField(
        label="Son Kullanma Tarihi",
        hint_text="AA/YY",
        max_length=5,
        bgcolor=theme.colors.background,
        border_radius=8,
        expand=True,
    )
    card_cvv_field = ft.TextField(
        label="CVV",
        hint_text="123",
        max_length=3,
        password=True,
        bgcolor=theme.colors.background,
        border_radius=8,
        expand=True,
    )
    card_section = ft.Column(
        controls=[
            ft.Text(
                "Ödeme Bilgileri",
                size=15,
                weight=ft.FontWeight.BOLD,
                color=theme.colors.text_primary,
            ),
            card_holder_field,
            card_number_field,
            ft.Row(controls=[card_expiry_field, card_cvv_field], spacing=8),
        ],
        spacing=10,
    )

    def _refresh_summary() -> None:
        summary = service.calculate_summary(
            event_id=event_id,
            category_code=state["category_code"],
            quantity=state["quantity"],
            is_student=is_student,
            now=now,
        )
        if summary is None:
            summary_total_text.value = "Toplam Tutar: 0.00 TL"
            discount_info_text.value = ""
            card_section.visible = False
        elif summary.is_free or summary.final_total == 0.0:
            summary_total_text.value = "Toplam Tutar: Ücretsiz (0 TL)"
            discount_info_text.value = "Ücretsiz etkinlik için ödeme adımı gerekmez (BR-4.6)."
            card_section.visible = False
        else:
            summary_total_text.value = f"Toplam Tutar: {summary.final_total:.2f} TL"
            notes = []
            if summary.is_early_bird:
                notes.append("Erken kayıt %20")
            if summary.is_student:
                notes.append("Öğrenci %25")
            discount_info_text.value = (
                f"Uygulanan indirimler: {', '.join(notes)} (-{summary.discount_amount:.2f} TL)"
                if notes
                else ""
            )
            card_section.visible = True

        qty_text.value = str(state["quantity"])
        _safe_update(qty_text)
        _safe_update(summary_total_text)
        _safe_update(discount_info_text)
        _safe_update(card_section)

    def _select_category(code: str) -> None:
        state["category_code"] = code
        _render_categories()
        _refresh_summary()

    def _render_categories() -> None:
        chips: List[ft.Control] = []
        for cat in categories:
            is_selected = cat.code == state["category_code"]
            price_str = "Ücretsiz" if cat.unit_price == 0 else f"{cat.unit_price:.0f} TL"
            chips.append(
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Text(
                                cat.name,
                                size=13,
                                weight=ft.FontWeight.BOLD,
                                color="#FFFFFF" if is_selected else theme.colors.text_primary,
                            ),
                            ft.Text(
                                price_str,
                                size=12,
                                color="#FFFFFF" if is_selected else theme.colors.primary,
                            ),
                        ],
                        spacing=2,
                    ),
                    bgcolor=theme.colors.primary if is_selected else theme.colors.background,
                    border=ft.Border.all(
                        1,
                        theme.colors.primary if is_selected else theme.colors.border,
                    ),
                    border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                    on_click=lambda _, c=cat.code: _select_category(c),
                    ink=True,
                )
            )
        category_row.controls = chips
        _safe_update(category_row)

    def _change_quantity(delta: int) -> None:
        new_qty = max(1, min(state["quantity"] + delta, MAX_TICKETS_PER_EVENT))
        state["quantity"] = new_qty
        _refresh_summary()

    def _handle_confirm_checkout(_=None) -> CheckoutResult:
        result = service.complete_checkout(
            event_id=event_id,
            category_code=state["category_code"],
            quantity=state["quantity"],
            seat_codes=initial_seats,
            user_id=user_id,
            is_student=is_student,
            card_holder=card_holder_field.value or "",
            card_number=card_number_field.value or "",
            expiry=card_expiry_field.value or "",
            cvv=card_cvv_field.value or "",
            now=now,
            persist=persist,
        )
        feedback_text.value = result.message
        feedback_text.color = theme.colors.success if result.success else theme.colors.error
        _safe_update(feedback_text)
        if result.success and on_checkout_success:
            on_checkout_success(result)
        return result

    confirm_button = ft.Button(
        "Ödemeyi Onayla",
        icon=ft.Icons.CHECK_CIRCLE_OUTLINE,
        bgcolor=theme.colors.primary,
        color="#FFFFFF",
        on_click=_handle_confirm_checkout,
    )

    _render_categories()
    _refresh_summary()

    seats_info = ", ".join(initial_seats) if initial_seats else "Otomatik atama"

    view = ft.View(
        route=ROUTE_PAYMENT,
        appbar=ft.AppBar(
            title=ft.Text("Bilet Seçimi ve Ödeme", weight=ft.FontWeight.BOLD),
            bgcolor=theme.colors.background,
            leading=ft.IconButton(
                icon=ft.Icons.ARROW_BACK,
                on_click=lambda _: on_back() if on_back else None,
            ),
            automatically_imply_leading=False,
        ),
        controls=[
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(
                            "Bilet Kategorisi",
                            size=15,
                            weight=ft.FontWeight.BOLD,
                            color=theme.colors.text_primary,
                        ),
                        category_row,
                        ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Text(
                                    f"Bilet Adedi (Maks. {MAX_TICKETS_PER_EVENT})",
                                    size=14,
                                    weight=ft.FontWeight.W_500,
                                    color=theme.colors.text_primary,
                                ),
                                ft.Row(
                                    controls=[
                                        ft.IconButton(
                                            icon=ft.Icons.REMOVE_CIRCLE_OUTLINE,
                                            on_click=lambda _: _change_quantity(-1),
                                        ),
                                        qty_text,
                                        ft.IconButton(
                                            icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                                            on_click=lambda _: _change_quantity(1),
                                        ),
                                    ],
                                    spacing=4,
                                ),
                            ],
                        ),
                        ft.Container(
                            content=ft.Column(
                                controls=[
                                    ft.Text(
                                        f"Seçili Koltuklar: {seats_info}",
                                        size=13,
                                        color=theme.colors.text_secondary,
                                    ),
                                    summary_total_text,
                                    discount_info_text,
                                ],
                                spacing=4,
                            ),
                            padding=12,
                            border_radius=8,
                            bgcolor=theme.colors.background,
                            border=ft.Border.all(1, theme.colors.border),
                        ),
                        card_section,
                        feedback_text,
                        confirm_button,
                    ],
                    spacing=12,
                    scroll=ft.ScrollMode.AUTO,
                ),
                padding=16,
                expand=True,
            )
        ],
        navigation_bar=BottomNavBar(
            selected_index=index_for_route(ROUTE_EVENTS),
            on_change=on_nav_change,
            theme=theme,
        ),
        bgcolor=theme.colors.surface,
    )

    view.data = {
        "state": state,
        "categories": categories,
        "summary_total_text": summary_total_text,
        "feedback_text": feedback_text,
        "card_holder_field": card_holder_field,
        "card_number_field": card_number_field,
        "card_expiry_field": card_expiry_field,
        "card_cvv_field": card_cvv_field,
        "select_category": _select_category,
        "change_quantity": _change_quantity,
        "trigger_checkout": _handle_confirm_checkout,
    }
    return view


def build_payment_success_view(
    checkout_result: Optional[CheckoutResult] = None,
    on_nav_change: Optional[Callable[[int], None]] = None,
    on_done: Optional[Callable[[], None]] = None,
    theme=DEFAULT_THEME,
) -> ft.View:
    """Satın alma onaylandıktan sonra gösterilen başarılı onay ekranı (TG-239)."""
    title = checkout_result.event_title if checkout_result else "Etkinlik"
    cat_name = checkout_result.category_name if checkout_result else "Standart"
    qty = checkout_result.quantity if checkout_result else 1
    total = (
        "Ücretsiz"
        if checkout_result and checkout_result.total_paid == 0
        else f"{checkout_result.total_paid:.2f} TL"
        if checkout_result
        else "0.00 TL"
    )
    qr_list = ", ".join(checkout_result.qr_codes) if checkout_result else "-"

    view = ft.View(
        route=ROUTE_PAYMENT_SUCCESS,
        appbar=ft.AppBar(
            title=ft.Text("Satın Alma Onayı", weight=ft.FontWeight.BOLD),
            bgcolor=theme.colors.background,
            automatically_imply_leading=False,
        ),
        controls=[
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Icon(
                            ft.Icons.CHECK_CIRCLE,
                            size=56,
                            color=theme.colors.success,
                        ),
                        ft.Text(
                            "Satın Alma Başarılı!",
                            size=20,
                            weight=ft.FontWeight.BOLD,
                            color=theme.colors.success,
                        ),
                        ft.Container(
                            content=ft.Column(
                                controls=[
                                    ft.Text(f"Etkinlik: {title}", size=14),
                                    ft.Text(f"Bilet Türü: {cat_name}", size=14),
                                    ft.Text(f"Adet: {qty}", size=14),
                                    ft.Text(
                                        f"Ödenen Tutar: {total}",
                                        size=15,
                                        weight=ft.FontWeight.BOLD,
                                        color=theme.colors.primary,
                                    ),
                                    ft.Text(f"Bilet QR Kodları: {qr_list}", size=12),
                                ],
                                spacing=6,
                            ),
                            padding=14,
                            border_radius=8,
                            bgcolor=theme.colors.background,
                            border=ft.Border.all(1, theme.colors.border),
                        ),
                        ft.Button(
                            "Ana Sayfaya Dön",
                            icon=ft.Icons.HOME,
                            bgcolor=theme.colors.primary,
                            color="#FFFFFF",
                            on_click=lambda _: on_done() if on_done else None,
                        ),
                    ],
                    spacing=14,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=20,
                expand=True,
            )
        ],
        navigation_bar=BottomNavBar(
            selected_index=index_for_route(ROUTE_EVENTS),
            on_change=on_nav_change,
            theme=theme,
        ),
        bgcolor=theme.colors.surface,
    )
    view.data = {"checkout_result": checkout_result}
    return view
