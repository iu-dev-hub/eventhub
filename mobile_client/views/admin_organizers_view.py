"""Admin-only pending organizers approval view for EventHub mobile client (BR-1.5, BR-1.8)."""

from typing import Callable, Optional

import flet as ft

from mobile_client.core.routes import ROUTE_ADMIN_ORGANIZERS
from mobile_client.core.theme import DEFAULT_THEME
from mobile_client.models.user import User
from mobile_client.services.auth_service import AuthService
from mobile_client.views.auth_view import _resolve_page, show_toast


def build_admin_organizers_view(
    auth_service: Optional[AuthService] = None,
    current_user: Optional[User] = None,
    on_back: Optional[Callable[[], None]] = None,
    page: Optional[ft.Page] = None,
    theme=DEFAULT_THEME,
) -> ft.View:
    """Yalnızca yöneticiye (admin) açık Onay Bekleyen Organizatörler sayfası (BR-1.5, BR-1.8)."""
    appbar = ft.AppBar(
        title=ft.Text("Onay Bekleyen Organizatörler", weight=ft.FontWeight.BOLD),
        bgcolor=theme.colors.background,
        leading=ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Geri Dön",
            on_click=lambda _: on_back() if on_back else None,
        ),
    )

    if current_user is None or current_user.role != "admin":
        return ft.View(
            route=ROUTE_ADMIN_ORGANIZERS,
            appbar=appbar,
            bgcolor=theme.colors.surface,
            controls=[
                ft.Container(
                    padding=16,
                    content=ft.Column(
                        spacing=12,
                        controls=[
                            ft.Text(
                                "Bu sayfaya yalnızca yöneticiler (admin) erişebilir.",
                                size=14,
                                weight=ft.FontWeight.W_600,
                                color=theme.colors.error,
                            ),
                            ft.OutlinedButton(
                                "Profile Dön",
                                icon=ft.Icons.ARROW_BACK,
                                on_click=lambda _: on_back() if on_back else None,
                            ),
                        ],
                    ),
                )
            ],
        )

    service = auth_service or AuthService()
    pending_column = ft.Column(spacing=10)
    approved_column = ft.Column(spacing=8)

    def _handle_approve(org_id: int, e: Optional[ft.ControlEvent] = None) -> None:
        active_page = _resolve_page(e, page)
        result = service.approve_organizer(org_id, acting_user=current_user)
        show_toast(active_page, result.message, is_error=not result.success)
        if result.success:
            _render_lists()
        if active_page is not None:
            active_page.update()

    def _render_lists() -> None:
        try:
            pending_list = service.get_pending_organizers()
            approved_list = service.get_approved_organizers()
        except Exception:
            pending_list = []
            approved_list = []

        if not pending_list:
            pending_column.controls = [
                ft.Container(
                    padding=16,
                    border_radius=8,
                    bgcolor=theme.colors.surface,
                    border=ft.Border.all(1, theme.colors.border),
                    content=ft.Row(
                        spacing=10,
                        controls=[
                            ft.Icon(
                                ft.Icons.CHECK_CIRCLE_OUTLINE,
                                color=theme.colors.success,
                                size=22,
                            ),
                            ft.Text(
                                "Onay bekleyen organizatör bulunmuyor.",
                                size=13,
                                color=theme.colors.text_secondary,
                            ),
                        ],
                    ),
                )
            ]
        else:
            pending_cards = []
            for org in pending_list:
                full_name = f"{org.first_name} {org.last_name}".strip() or "Organizatör"
                pending_cards.append(
                    ft.Container(
                        padding=14,
                        border_radius=8,
                        bgcolor=theme.colors.surface,
                        border=ft.Border.all(1, theme.colors.border),
                        content=ft.Column(
                            spacing=10,
                            controls=[
                                ft.Row(
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.Column(
                                            spacing=2,
                                            expand=True,
                                            controls=[
                                                ft.Text(
                                                    full_name,
                                                    size=15,
                                                    weight=ft.FontWeight.BOLD,
                                                    color=theme.colors.text_primary,
                                                ),
                                                ft.Text(
                                                    org.email,
                                                    size=13,
                                                    color=theme.colors.text_secondary,
                                                ),
                                            ],
                                        ),
                                        ft.Container(
                                            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                                            border_radius=6,
                                            bgcolor="#FFFBEB",
                                            border=ft.Border.all(1, theme.colors.warning),
                                            content=ft.Text(
                                                "Onay Bekliyor",
                                                size=11,
                                                weight=ft.FontWeight.W_600,
                                                color=theme.colors.warning,
                                            ),
                                        ),
                                    ],
                                ),
                                ft.FilledButton(
                                    "Onayla",
                                    icon=ft.Icons.HOW_TO_REG,
                                    on_click=lambda e, oid=org.id: _handle_approve(oid, e),
                                    style=ft.ButtonStyle(
                                        color=theme.colors.background,
                                        bgcolor=theme.colors.success,
                                    ),
                                ),
                            ],
                        ),
                    )
                )
            pending_column.controls = pending_cards

        if not approved_list:
            approved_column.controls = [
                ft.Text(
                    "Onaylı organizatör bulunmuyor.",
                    size=13,
                    color=theme.colors.text_secondary,
                )
            ]
        else:
            approved_cards = []
            for org in approved_list:
                full_name = f"{org.first_name} {org.last_name}".strip() or "Organizatör"
                approved_cards.append(
                    ft.Container(
                        padding=12,
                        border_radius=8,
                        bgcolor=theme.colors.surface,
                        border=ft.Border.all(1, theme.colors.border),
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Column(
                                    spacing=2,
                                    expand=True,
                                    controls=[
                                        ft.Text(
                                            full_name,
                                            size=14,
                                            weight=ft.FontWeight.W_600,
                                            color=theme.colors.text_primary,
                                        ),
                                        ft.Text(
                                            org.email,
                                            size=12,
                                            color=theme.colors.text_secondary,
                                        ),
                                    ],
                                ),
                                ft.Container(
                                    padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                                    border_radius=6,
                                    bgcolor="#ECFDF5",
                                    border=ft.Border.all(1, theme.colors.success),
                                    content=ft.Text(
                                        "Onaylı",
                                        size=11,
                                        weight=ft.FontWeight.W_600,
                                        color=theme.colors.success,
                                    ),
                                ),
                            ],
                        ),
                    )
                )
            approved_column.controls = approved_cards

    _render_lists()

    pending_section = ft.Container(
        padding=20,
        border_radius=8,
        bgcolor=theme.colors.background,
        border=ft.Border.all(1, theme.colors.border),
        content=ft.Column(
            spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                ft.Text(
                    "Onay Bekleyen Organizatörler (BR-1.5)",
                    size=17,
                    weight=ft.FontWeight.BOLD,
                    color=theme.colors.text_primary,
                ),
                ft.Text(
                    "Onaylanmamış organizatörler onay verilene kadar sisteme giriş yapamaz.",
                    size=12,
                    color=theme.colors.text_secondary,
                ),
                pending_column,
            ],
        ),
    )

    approved_section = ft.Container(
        padding=20,
        border_radius=8,
        bgcolor=theme.colors.background,
        border=ft.Border.all(1, theme.colors.border),
        content=ft.Column(
            spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                ft.Text(
                    "Onaylı Organizatörler",
                    size=16,
                    weight=ft.FontWeight.BOLD,
                    color=theme.colors.text_primary,
                ),
                approved_column,
            ],
        ),
    )

    back_button = ft.OutlinedButton(
        "Profile Dön",
        icon=ft.Icons.ARROW_BACK,
        height=44,
        on_click=lambda _: on_back() if on_back else None,
    )

    return ft.View(
        route=ROUTE_ADMIN_ORGANIZERS,
        appbar=appbar,
        bgcolor=theme.colors.surface,
        scroll=ft.ScrollMode.AUTO,
        controls=[
            ft.Container(
                padding=16,
                content=ft.Column(
                    spacing=16,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    controls=[pending_section, approved_section, back_button],
                ),
            )
        ],
    )
