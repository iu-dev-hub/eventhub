"""My Tickets page with Active and Past/Cancelled tabs (TG-160, TG-254)."""

from typing import Callable, List, Optional

import flet as ft

from mobile_client.components.navbar import BottomNavBar
from mobile_client.components.ticket_card import TicketCard
from mobile_client.core.routes import ROUTE_TICKETS, index_for_route
from mobile_client.core.theme import DEFAULT_THEME
from mobile_client.models.ticket import Ticket
from mobile_client.services.my_tickets_service import MyTicketsService, TicketDisplayItem

EMPTY_ACTIVE_MESSAGE = "Aktif biletiniz bulunmamaktadır."
EMPTY_PAST_MESSAGE = "Geçmiş veya iptal edilmiş biletiniz bulunmamaktadır."


def _safe_update(control: ft.Control) -> None:
    try:
        if control.page is not None:
            control.update()
    except (RuntimeError, AttributeError):
        pass


def build_tickets_view(
    on_nav_change: Optional[Callable[[int], None]] = None,
    my_tickets_service: Optional[MyTicketsService] = None,
    on_ticket_click: Optional[Callable[[Ticket], None]] = None,
    user_id: Optional[int] = None,
    initial_tab: str = "active",
    theme=DEFAULT_THEME,
) -> ft.View:
    """Biletlerim sayfası: Aktif ve Geçmiş/İptal sekmeleri ile bilet kartları (TG-254)."""
    service = my_tickets_service or MyTicketsService()
    state = {"tab": initial_tab if initial_tab in ("active", "past") else "active"}

    tabs_row = ft.Row(spacing=8)
    tickets_column = ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO)

    def _render_tabs() -> None:
        tab_defs = [
            ("active", "Aktif Biletler"),
            ("past", "Geçmiş / İptal"),
        ]
        controls: List[ft.Control] = []
        for tab_key, label in tab_defs:
            is_selected = state["tab"] == tab_key
            controls.append(
                ft.Container(
                    content=ft.Text(
                        label,
                        size=13,
                        weight=ft.FontWeight.BOLD if is_selected else ft.FontWeight.W_500,
                        color="#FFFFFF" if is_selected else theme.colors.text_primary,
                    ),
                    bgcolor=theme.colors.primary if is_selected else theme.colors.background,
                    border=ft.Border.all(
                        1,
                        theme.colors.primary if is_selected else theme.colors.border,
                    ),
                    border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                    on_click=lambda _, key=tab_key: _select_tab(key),
                    ink=True,
                    expand=True,
                    alignment=ft.Alignment.CENTER,
                )
            )
        tabs_row.controls = controls
        _safe_update(tabs_row)

    def _render_tickets() -> List[TicketDisplayItem]:
        grouped = service.get_user_tickets(user_id=user_id)
        items = grouped["active"] if state["tab"] == "active" else grouped["past"]
        if not items:
            empty_msg = EMPTY_ACTIVE_MESSAGE if state["tab"] == "active" else EMPTY_PAST_MESSAGE
            tickets_column.controls = [
                ft.Container(
                    content=ft.Text(
                        empty_msg,
                        size=14,
                        color=theme.colors.text_secondary,
                    ),
                    padding=16,
                )
            ]
        else:
            tickets_column.controls = [
                TicketCard(
                    ticket=item.ticket,
                    event_title=item.event_title,
                    on_click=on_ticket_click,
                    theme=theme,
                )
                for item in items
            ]
        _safe_update(tickets_column)
        return items

    def _select_tab(tab_key: str) -> None:
        state["tab"] = tab_key
        _render_tabs()
        _render_tickets()

    _render_tabs()
    _render_tickets()

    view = ft.View(
        route=ROUTE_TICKETS,
        appbar=ft.AppBar(
            title=ft.Text("Biletlerim", weight=ft.FontWeight.BOLD),
            bgcolor=theme.colors.background,
            automatically_imply_leading=False,
        ),
        controls=[
            ft.Container(
                content=ft.Column(
                    controls=[
                        tabs_row,
                        tickets_column,
                    ],
                    spacing=12,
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
        "state": state,
        "tabs_row": tabs_row,
        "tickets_column": tickets_column,
        "select_tab": _select_tab,
    }
    return view
