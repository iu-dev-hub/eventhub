"""Admin-only venue creation view for EventHub mobile client (BR-2.1, BR-1.8)."""

from typing import Callable, Optional

import flet as ft

from mobile_client.core.routes import ROUTE_ADMIN_ADD_VENUE
from mobile_client.core.theme import DEFAULT_THEME
from mobile_client.models.user import User
from mobile_client.services.venue_service import VenueService
from mobile_client.views.auth_view import (
    _build_alert_banner,
    _resolve_page,
    _styled_text_field,
    show_toast,
)


def build_admin_venue_view(
    venue_service: Optional[VenueService] = None,
    current_user: Optional[User] = None,
    on_back: Optional[Callable[[], None]] = None,
    page: Optional[ft.Page] = None,
    theme=DEFAULT_THEME,
) -> ft.View:
    """Yalnızca yöneticiye (admin) açık Salon Ekleme sayfası (BR-2.1, BR-1.8)."""
    appbar = ft.AppBar(
        title=ft.Text("Salon Ekle", weight=ft.FontWeight.BOLD),
        bgcolor=theme.colors.background,
        leading=ft.IconButton(
            icon=ft.Icons.ARROW_BACK,
            tooltip="Geri Dön",
            on_click=lambda _: on_back() if on_back else None,
        ),
    )

    if current_user is None or current_user.role != "admin":
        return ft.View(
            route=ROUTE_ADMIN_ADD_VENUE,
            appbar=appbar,
            bgcolor=theme.colors.surface,
            controls=[
                ft.Container(
                    padding=16,
                    content=ft.Column(
                        spacing=12,
                        controls=[
                            ft.Text(
                                "Bu sayfaya yalnızca yöneticiler (admin) erişebilir (BR-2.1).",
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

    service = venue_service or VenueService()
    alert_banner, alert_text = _build_alert_banner()

    name_field = _styled_text_field(
        label="Salon Adı",
        hint_text="Örn: Merkez Konferans Salonu",
        prefix_icon=ft.Icons.MEETING_ROOM_OUTLINED,
    )
    address_field = ft.TextField(
        label="Salon Adresi",
        hint_text="Örn: IÜ Suveren Kampüsü, Mühendislik Fakültesi",
        prefix_icon=ft.Icons.LOCATION_ON_OUTLINED,
        multiline=True,
        min_lines=2,
        max_lines=3,
        bgcolor=theme.colors.surface,
        border_color=theme.colors.border,
        focused_border_color=theme.colors.primary,
        border_radius=8,
    )
    capacity_field = _styled_text_field(
        label="Kapasite",
        hint_text="Şablon seçildiğinde önerilen kapasite doldurulur",
        prefix_icon=ft.Icons.PEOPLE_OUTLINE,
        keyboard_type=ft.KeyboardType.NUMBER,
    )

    template_info_text = ft.Text(
        "",
        size=12,
        color=theme.colors.secondary,
        expand=True,
    )
    template_info_box = ft.Container(
        visible=False,
        bgcolor="#EFF6FF",
        border=ft.Border.all(1, theme.colors.info),
        border_radius=8,
        padding=10,
        content=ft.Row(
            spacing=8,
            controls=[
                ft.Icon(ft.Icons.INFO_OUTLINE, color=theme.colors.info, size=18),
                template_info_text,
            ],
        ),
    )

    venues_list_column = ft.Column(spacing=8)

    def _render_venues_list() -> None:
        try:
            venues = service.list_venues()
        except Exception:
            venues = []

        if not venues:
            venues_list_column.controls = [
                ft.Text(
                    "Kayıtlı salon bulunmuyor.",
                    size=13,
                    color=theme.colors.text_secondary,
                )
            ]
            return

        cards = []
        for venue in venues:
            cards.append(
                ft.Container(
                    padding=12,
                    border_radius=8,
                    bgcolor=theme.colors.surface,
                    border=ft.Border.all(1, theme.colors.border),
                    content=ft.Column(
                        spacing=4,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(
                                        venue.name,
                                        size=14,
                                        weight=ft.FontWeight.BOLD,
                                        color=theme.colors.text_primary,
                                        expand=True,
                                    ),
                                    ft.Container(
                                        padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                                        border_radius=6,
                                        bgcolor="#EFF6FF",
                                        border=ft.Border.all(1, theme.colors.info),
                                        content=ft.Text(
                                            f"{venue.capacity} kişi",
                                            size=11,
                                            weight=ft.FontWeight.W_600,
                                            color=theme.colors.secondary,
                                        ),
                                    ),
                                ],
                            ),
                            ft.Text(
                                venue.address,
                                size=12,
                                color=theme.colors.text_secondary,
                            ),
                        ],
                    ),
                )
            )
        venues_list_column.controls = cards

    _render_venues_list()

    def handle_submit(e: Optional[ft.ControlEvent] = None) -> None:
        active_page = _resolve_page(e, page)
        name_field.error = None
        address_field.error = None
        capacity_field.error = None
        alert_banner.visible = False

        result = service.create_venue(
            name=name_field.value or "",
            address=address_field.value or "",
            capacity=capacity_field.value,
            acting_user=current_user,
        )

        if not result.success:
            if result.field_errors:
                name_field.error = result.field_errors.get("name")
                address_field.error = result.field_errors.get("address")
                capacity_field.error = result.field_errors.get("capacity")
            alert_text.value = result.message
            alert_banner.visible = True
            show_toast(active_page, result.message, is_error=True)
            if active_page is not None:
                active_page.update()
            return

        name_field.value = ""
        address_field.value = ""
        capacity_field.value = ""
        template_info_box.visible = False
        _render_venues_list()
        show_toast(active_page, result.message, is_error=False)
        if active_page is not None:
            active_page.update()

    save_button = ft.FilledButton(
        "Salonu Kaydet",
        icon=ft.Icons.SAVE,
        height=46,
        on_click=handle_submit,
        style=ft.ButtonStyle(
            color=theme.colors.background,
            bgcolor=theme.colors.primary,
        ),
    )

    cancel_button = ft.OutlinedButton(
        "İptal / Profile Dön",
        icon=ft.Icons.ARROW_BACK,
        height=44,
        on_click=lambda _: on_back() if on_back else None,
    )

    form_card = ft.Container(
        padding=20,
        border_radius=8,
        bgcolor=theme.colors.background,
        border=ft.Border.all(1, theme.colors.border),
        content=ft.Column(
            spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                ft.Text(
                    "Yeni Salon Tanımla (BR-2.1)",
                    size=18,
                    weight=ft.FontWeight.BOLD,
                    color=theme.colors.text_primary,
                ),
                ft.Text(
                    "Salon tipi şablonunu seçin, bilgileri doldurun ve kaydedin.",
                    size=13,
                    color=theme.colors.text_secondary,
                ),
                alert_banner,
                template_info_box,
                name_field,
                address_field,
                capacity_field,
                save_button,
                cancel_button,
            ],
        ),
    )

    existing_venues_card = ft.Container(
        padding=20,
        border_radius=8,
        bgcolor=theme.colors.background,
        border=ft.Border.all(1, theme.colors.border),
        content=ft.Column(
            spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                ft.Text(
                    "Kayıtlı Salonlar (venues.json)",
                    size=16,
                    weight=ft.FontWeight.BOLD,
                    color=theme.colors.text_primary,
                ),
                venues_list_column,
            ],
        ),
    )

    return ft.View(
        route=ROUTE_ADMIN_ADD_VENUE,
        appbar=appbar,
        bgcolor=theme.colors.surface,
        scroll=ft.ScrollMode.AUTO,
        controls=[
            ft.Container(
                padding=16,
                content=ft.Column(
                    spacing=16,
                    controls=[form_card, existing_venues_card],
                ),
            )
        ],
    )
