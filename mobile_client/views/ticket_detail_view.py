"""Ticket detail, QR code display, and cancel confirmation dialog view (TG-254)."""

from datetime import datetime
from typing import Callable, Optional

import flet as ft

from mobile_client.components.event_card import _format_event_datetime
from mobile_client.components.navbar import BottomNavBar
from mobile_client.core.routes import ROUTE_TICKET_DETAIL, ROUTE_TICKETS, index_for_route
from mobile_client.core.theme import DEFAULT_THEME, TICKET_STATUS_COLORS
from mobile_client.services.my_tickets_service import CancelTicketResult, MyTicketsService


def _safe_update(control: ft.Control) -> None:
    try:
        if control.page is not None:
            control.update()
    except (RuntimeError, AttributeError):
        pass


def build_ticket_detail_view(
    ticket_id: int = 1,
    my_tickets_service: Optional[MyTicketsService] = None,
    on_nav_change: Optional[Callable[[int], None]] = None,
    on_back: Optional[Callable[[], None]] = None,
    on_cancelled: Optional[Callable[[CancelTicketResult], None]] = None,
    user_id: Optional[int] = None,
    page: Optional[ft.Page] = None,
    now: Optional[datetime] = None,
    persist: bool = True,
    theme=DEFAULT_THEME,
) -> ft.View:
    """Bilet detayı, QR kod gösterimi ve Bileti İptal Et onay akışı (TG-254)."""
    service = my_tickets_service or MyTicketsService()
    detail = service.get_ticket_detail(ticket_id=ticket_id, user_id=user_id)

    if detail is None:
        return ft.View(
            route=ROUTE_TICKET_DETAIL,
            appbar=ft.AppBar(
                title=ft.Text("Bilet Detayı", weight=ft.FontWeight.BOLD),
                bgcolor=theme.colors.background,
                leading=ft.IconButton(
                    icon=ft.Icons.ARROW_BACK,
                    on_click=lambda _: on_back() if on_back else None,
                ),
                automatically_imply_leading=False,
            ),
            controls=[
                ft.Container(
                    content=ft.Text(
                        "Bilet bulunamadı.",
                        size=14,
                        color=theme.colors.error,
                    ),
                    padding=16,
                )
            ],
            navigation_bar=BottomNavBar(
                selected_index=index_for_route(ROUTE_TICKETS),
                on_change=on_nav_change,
                theme=theme,
            ),
            bgcolor=theme.colors.surface,
        )

    status_color = TICKET_STATUS_COLORS.get(detail.ticket.status, theme.colors.text_secondary)
    status_text = ft.Text(
        detail.status_label,
        size=13,
        weight=ft.FontWeight.BOLD,
        color=status_color,
    )
    feedback_text = ft.Text("", size=13, weight=ft.FontWeight.W_500)
    qr_display_code = detail.ticket.qr_code or f"TKT-{detail.ticket.id:06d}"

    def _show_notification(msg: str, is_error: bool = False) -> None:
        feedback_text.value = msg
        feedback_text.color = theme.colors.error if is_error else theme.colors.success
        _safe_update(feedback_text)
        if page is not None:
            try:
                page.snack_bar = ft.SnackBar(
                    content=ft.Text(msg, color="#FFFFFF"),
                    bgcolor=theme.colors.error if is_error else theme.colors.success,
                    open=True,
                )
                page.update()
            except Exception:
                pass

    def _confirm_cancel(_=None) -> CancelTicketResult:
        if page is not None and getattr(confirm_dialog, "open", False):
            confirm_dialog.open = False
            try:
                page.update()
            except Exception:
                pass

        result = service.cancel_ticket(
            ticket_id=detail.ticket.id,
            user_id=user_id,
            now=now,
            persist=persist,
        )
        if result.success:
            status_text.value = "İptal edildi"
            status_text.color = TICKET_STATUS_COLORS.get("cancelled", theme.colors.text_secondary)
            cancel_button.visible = False
            _safe_update(status_text)
            _safe_update(cancel_button)
            _show_notification(result.message, is_error=False)
            if on_cancelled:
                on_cancelled(result)
        else:
            _show_notification(result.message, is_error=True)
        return result

    def _close_dialog(_=None) -> None:
        confirm_dialog.open = False
        if page is not None:
            try:
                page.update()
            except Exception:
                pass

    confirm_dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Bilet İptali"),
        content=ft.Text("Bu bileti iptal etmek istediğinize emin misiniz?"),
        actions=[
            ft.TextButton("Vazgeç", on_click=_close_dialog),
            ft.Button(
                "Evet, İptal Et",
                bgcolor=theme.colors.error,
                color="#FFFFFF",
                on_click=_confirm_cancel,
            ),
        ],
    )

    def _open_cancel_dialog(_=None) -> None:
        confirm_dialog.open = True
        if page is not None:
            try:
                if confirm_dialog not in getattr(page, "overlay", []):
                    page.overlay.append(confirm_dialog)
                page.update()
            except Exception:
                pass

    cancel_button = ft.Button(
        "Bileti İptal Et",
        icon=ft.Icons.CANCEL_OUTLINED,
        bgcolor=theme.colors.error,
        color="#FFFFFF",
        visible=detail.can_cancel,
        on_click=_open_cancel_dialog,
    )

    qr_card = ft.Container(
        content=ft.Column(
            controls=[
                ft.Icon(
                    ft.Icons.QR_CODE_2,
                    size=120,
                    color=theme.colors.text_primary,
                ),
                ft.Text(
                    qr_display_code,
                    size=14,
                    weight=ft.FontWeight.BOLD,
                    color=theme.colors.primary,
                ),
                ft.Text(
                    "Girişte bu QR kodu okutunuz (BR-3.6).",
                    size=12,
                    color=theme.colors.text_secondary,
                ),
            ],
            spacing=8,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=18,
        border_radius=10,
        bgcolor=theme.colors.background,
        border=ft.Border.all(1, theme.colors.border),
        alignment=ft.Alignment.CENTER,
    )

    info_card = ft.Container(
        content=ft.Column(
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            detail.event_category,
                            size=12,
                            weight=ft.FontWeight.BOLD,
                            color=theme.colors.primary,
                        ),
                        status_text,
                    ],
                ),
                ft.Text(
                    detail.event_title,
                    size=18,
                    weight=ft.FontWeight.BOLD,
                    color=theme.colors.text_primary,
                ),
                ft.Text(
                    f"Tarih: {_format_event_datetime(detail.event_start_time)}",
                    size=13,
                    color=theme.colors.text_primary,
                ),
                ft.Text(
                    f"Konum: {detail.venue_name}",
                    size=13,
                    color=theme.colors.text_primary,
                ),
                ft.Text(
                    f"Bilet No: #{detail.ticket.id}",
                    size=12,
                    color=theme.colors.text_secondary,
                ),
            ],
            spacing=6,
        ),
        padding=14,
        border_radius=8,
        bgcolor=theme.colors.background,
        border=ft.Border.all(1, theme.colors.border),
    )

    view = ft.View(
        route=ROUTE_TICKET_DETAIL,
        appbar=ft.AppBar(
            title=ft.Text("Bilet Detayı", weight=ft.FontWeight.BOLD),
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
                        info_card,
                        qr_card,
                        feedback_text,
                        cancel_button,
                    ],
                    spacing=14,
                    scroll=ft.ScrollMode.AUTO,
                ),
                padding=16,
                expand=True,
            )
        ],
        navigation_bar=BottomNavBar(
            selected_index=index_for_route(ROUTE_TICKETS),
            on_change=on_nav_change,
            theme=theme,
        ),
        bgcolor=theme.colors.surface,
    )

    view.data = {
        "detail": detail,
        "qr_code": qr_display_code,
        "status_text": status_text,
        "feedback_text": feedback_text,
        "cancel_button": cancel_button,
        "confirm_dialog": confirm_dialog,
        "open_cancel_dialog": _open_cancel_dialog,
        "confirm_cancel": _confirm_cancel,
    }
    return view
