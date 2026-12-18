"""EventHub mobile client entrypoint and navigation router (TG-160..TG-254)."""

from typing import Callable, Optional

import flet as ft

from mobile_client.core.constants import (
    TOKEN_STORAGE_KEY,
    USER_EMAIL_STORAGE_KEY,
    USER_ID_STORAGE_KEY,
)
from mobile_client.core.routes import (
    DEFAULT_ROUTE,
    ROUTE_ADMIN_ADD_VENUE,
    ROUTE_ADMIN_ORGANIZERS,
    ROUTE_EVENT_DETAIL,
    ROUTE_EVENTS,
    ROUTE_LOGIN,
    ROUTE_PAYMENT,
    ROUTE_PAYMENT_SUCCESS,
    ROUTE_PROFILE,
    ROUTE_REGISTER,
    ROUTE_TICKET_DETAIL,
    ROUTE_TICKETS,
    is_admin_route,
    is_auth_route,
    normalize_route,
    route_for_index,
)
from mobile_client.core.theme import DEFAULT_THEME
from mobile_client.models.event import Event
from mobile_client.models.ticket import Ticket
from mobile_client.services.api_client import BackendApiClient
from mobile_client.services.auth_service import AuthResult, AuthService
from mobile_client.services.checkout_service import CheckoutResult, CheckoutService
from mobile_client.services.event_service import EventService
from mobile_client.services.my_tickets_service import CancelTicketResult, MyTicketsService
from mobile_client.services.participation_service import (
    ParticipationService,
    ReservationResult,
)
from mobile_client.services.venue_service import VenueService
from mobile_client.views import (
    build_admin_organizers_view,
    build_admin_venue_view,
    build_checkout_payment_view,
    build_event_detail_view,
    build_events_view,
    build_login_view,
    build_payment_success_view,
    build_profile_view,
    build_register_view,
    build_ticket_detail_view,
    build_tickets_view,
)
from mobile_client.views.auth_view import show_toast


def build_view_for_route(
    route: str,
    on_nav_change: Optional[Callable[[int], None]] = None,
    auth_service: Optional[AuthService] = None,
    on_navigate: Optional[Callable[[str], None]] = None,
    on_login_success: Optional[Callable[[AuthResult], None]] = None,
    on_register_success: Optional[Callable[[AuthResult], None]] = None,
    on_logout: Optional[Callable[[], None]] = None,
    page: Optional[ft.Page] = None,
    initial_login_email: str = "",
    selected_event_id: int = 1,
    selected_ticket_id: int = 1,
    participation_service: Optional[ParticipationService] = None,
    checkout_service: Optional[CheckoutService] = None,
    my_tickets_service: Optional[MyTicketsService] = None,
    last_reservation: Optional[ReservationResult] = None,
    last_checkout_result: Optional[CheckoutResult] = None,
    on_event_click: Optional[Callable[[Event], None]] = None,
    on_ticket_click: Optional[Callable[[Ticket], None]] = None,
    on_purchase_success: Optional[Callable[[ReservationResult], None]] = None,
    on_checkout_success: Optional[Callable[[CheckoutResult], None]] = None,
    on_ticket_cancelled: Optional[Callable[[CancelTicketResult], None]] = None,
    on_back: Optional[Callable[[], None]] = None,
    venue_service: Optional[VenueService] = None,
    event_service: Optional[EventService] = None,
) -> ft.View:
    """Verilen rotaya karşılık gelen sayfa görünümünü oluşturur."""
    normalized = normalize_route(route)
    current_user = auth_service.current_user if auth_service else None
    current_user_id = current_user.id if current_user else None

    if normalized == ROUTE_LOGIN:
        return build_login_view(
            auth_service=auth_service,
            on_login_success=on_login_success,
            on_navigate=on_navigate,
            page=page,
            initial_email=initial_login_email,
        )
    if normalized == ROUTE_REGISTER:
        return build_register_view(
            auth_service=auth_service,
            on_register_success=on_register_success,
            on_navigate=on_navigate,
            page=page,
        )
    if normalized == ROUTE_TICKETS:
        return build_tickets_view(
            on_nav_change=on_nav_change,
            my_tickets_service=my_tickets_service,
            on_ticket_click=on_ticket_click,
            user_id=current_user_id,
        )
    if normalized == ROUTE_TICKET_DETAIL:
        return build_ticket_detail_view(
            ticket_id=selected_ticket_id,
            my_tickets_service=my_tickets_service,
            on_nav_change=on_nav_change,
            on_back=lambda: on_navigate(ROUTE_TICKETS) if on_navigate else None,
            on_cancelled=on_ticket_cancelled,
            user_id=current_user_id,
            page=page,
        )
    if normalized == ROUTE_PROFILE:
        current_user = auth_service.current_user if auth_service else None
        pending_count = 0
        if auth_service and current_user and current_user.role == "admin":
            try:
                pending_count = len(auth_service.get_pending_organizers())
            except Exception:
                pending_count = 0
        return build_profile_view(
            on_nav_change=on_nav_change,
            user=current_user,
            on_logout=on_logout,
            on_navigate=on_navigate,
            pending_organizer_count=pending_count,
        )
    if normalized == ROUTE_ADMIN_ADD_VENUE:
        current_user = auth_service.current_user if auth_service else None
        return build_admin_venue_view(
            venue_service=venue_service,
            current_user=current_user,
            on_back=lambda: on_navigate(ROUTE_PROFILE) if on_navigate else None,
            page=page,
        )
    if normalized == ROUTE_ADMIN_ORGANIZERS:
        current_user = auth_service.current_user if auth_service else None
        return build_admin_organizers_view(
            auth_service=auth_service,
            current_user=current_user,
            on_back=lambda: on_navigate(ROUTE_PROFILE) if on_navigate else None,
            page=page,
        )
    if normalized == ROUTE_EVENT_DETAIL:
        return build_event_detail_view(
            event_id=selected_event_id,
            participation_service=participation_service,
            on_nav_change=on_nav_change,
            on_back=on_back,
            on_purchase_success=on_purchase_success,
            user_id=current_user_id,
            is_student=bool(current_user.is_student) if current_user else False,
        )
    if normalized == ROUTE_PAYMENT:
        return build_checkout_payment_view(
            event_id=selected_event_id,
            reservation=last_reservation,
            checkout_service=checkout_service,
            on_nav_change=on_nav_change,
            on_back=on_back,
            on_checkout_success=on_checkout_success,
            user_id=current_user_id,
            is_student=bool(current_user.is_student) if current_user else False,
        )
    if normalized == ROUTE_PAYMENT_SUCCESS:
        return build_payment_success_view(
            checkout_result=last_checkout_result,
            on_nav_change=on_nav_change,
            on_done=on_back,
        )
    return build_events_view(
        event_service=event_service,
        on_nav_change=on_nav_change,
        on_event_click=on_event_click,
    )


def main(page: ft.Page, auth_service: Optional[AuthService] = None) -> None:
    """Uygulama başlangıcı, kimlik doğrulama koruması ve ekranlar arası gezinme."""
    page.title = DEFAULT_THEME.name
    page.bgcolor = DEFAULT_THEME.colors.surface
    # Tüm mobil servisler tek canlı sunucu istemcisini ve oturum çerezini paylaşır (mock yok).
    shared_api_client = (
        auth_service.api_client if auth_service is not None else BackendApiClient(strict=True)
    )
    service = auth_service or AuthService(api_client=shared_api_client)
    event_service = EventService(api_client=shared_api_client)
    participation_service = ParticipationService(
        event_service=event_service,
        api_client=shared_api_client,
    )
    checkout_service = CheckoutService(
        participation_service=participation_service,
        api_client=shared_api_client,
    )
    my_tickets_service = MyTicketsService(api_client=shared_api_client)
    venue_service = VenueService(api_client=shared_api_client)
    state = {
        "prefill_email": "",
        "prefs": None,
        "selected_event_id": 1,
        "selected_ticket_id": 1,
        "last_reservation": None,
        "last_checkout_result": None,
    }

    def _get_prefs() -> Optional[ft.SharedPreferences]:
        if state["prefs"] is None:
            try:
                state["prefs"] = ft.SharedPreferences()
            except Exception:
                return None
        return state["prefs"]

    async def _save_local_token(result: AuthResult) -> None:
        if not result.token or not result.user:
            return
        prefs = _get_prefs()
        if prefs is None:
            return
        try:
            await prefs.set(TOKEN_STORAGE_KEY, result.token)
            await prefs.set(USER_EMAIL_STORAGE_KEY, result.user.email)
            await prefs.set(USER_ID_STORAGE_KEY, str(result.user.id))
        except Exception:
            pass

    async def _clear_local_token() -> None:
        prefs = _get_prefs()
        if prefs is None:
            return
        try:
            await prefs.remove(TOKEN_STORAGE_KEY)
            await prefs.remove(USER_EMAIL_STORAGE_KEY)
            await prefs.remove(USER_ID_STORAGE_KEY)
        except Exception:
            pass

    async def _restore_local_session() -> None:
        prefs = _get_prefs()
        if prefs is None:
            return
        try:
            token = await prefs.get(TOKEN_STORAGE_KEY)
            email = await prefs.get(USER_EMAIL_STORAGE_KEY)
            if service.restore_session(
                str(token) if token else None,
                str(email) if email else None,
            ):
                render_route(DEFAULT_ROUTE)
        except Exception:
            pass

    def _run_background_task(coro_fn, *args) -> None:
        if hasattr(page, "run_task"):
            try:
                page.run_task(coro_fn, *args)
            except RuntimeError:
                pass

    def render_route(route: str) -> None:
        normalized = normalize_route(route)
        # Giriş yapmamış kullanıcı korumalı ekranlara erişmeye çalışırsa Login ekranına yönlendir.
        if not is_auth_route(normalized) and not service.is_authenticated:
            normalized = ROUTE_LOGIN
        elif is_auth_route(normalized) and service.is_authenticated:
            normalized = DEFAULT_ROUTE
        elif is_admin_route(normalized) and (
            service.current_user is None or service.current_user.role != "admin"
        ):
            show_toast(page, "Bu sayfaya yalnızca yöneticiler (admin) erişebilir.", is_error=True)
            normalized = DEFAULT_ROUTE

        page.route = normalized
        page.views.clear()
        page.views.append(
            build_view_for_route(
                normalized,
                on_nav_change=handle_nav_change,
                auth_service=service,
                on_navigate=render_route,
                on_login_success=handle_login_success,
                on_register_success=handle_register_success,
                on_logout=handle_logout,
                page=page,
                initial_login_email=state["prefill_email"],
                selected_event_id=state["selected_event_id"],
                selected_ticket_id=state["selected_ticket_id"],
                participation_service=participation_service,
                checkout_service=checkout_service,
                my_tickets_service=my_tickets_service,
                last_reservation=state["last_reservation"],
                last_checkout_result=state["last_checkout_result"],
                on_event_click=handle_event_click,
                on_ticket_click=handle_ticket_click,
                on_purchase_success=handle_purchase_success,
                on_checkout_success=handle_checkout_success,
                on_ticket_cancelled=handle_ticket_cancelled,
                on_back=lambda: render_route(ROUTE_EVENTS),
                venue_service=venue_service,
                event_service=event_service,
            )
        )
        page.update()

    def handle_event_click(event: Event) -> None:
        state["selected_event_id"] = event.id
        render_route(ROUTE_EVENT_DETAIL)

    def handle_ticket_click(ticket: Ticket) -> None:
        state["selected_ticket_id"] = ticket.id
        render_route(ROUTE_TICKET_DETAIL)

    def handle_ticket_cancelled(_: CancelTicketResult) -> None:
        render_route(ROUTE_TICKETS)

    def handle_purchase_success(reservation: ReservationResult) -> None:
        state["last_reservation"] = reservation
        render_route(reservation.redirect_route or ROUTE_PAYMENT)

    def handle_checkout_success(result: CheckoutResult) -> None:
        state["last_checkout_result"] = result
        render_route(result.redirect_route or ROUTE_PAYMENT_SUCCESS)

    def handle_nav_change(index: int) -> None:
        target_route = route_for_index(index)
        render_route(target_route)

    def handle_login_success(result: AuthResult) -> None:
        state["prefill_email"] = ""
        _run_background_task(_save_local_token, result)
        render_route(DEFAULT_ROUTE)

    def handle_register_success(result: AuthResult) -> None:
        if result.user:
            state["prefill_email"] = result.user.email
        render_route(ROUTE_LOGIN)

    def handle_logout() -> None:
        service.logout()
        _run_background_task(_clear_local_token)
        show_toast(page, "Oturum kapatıldı.", is_error=False)
        render_route(ROUTE_LOGIN)

    def handle_route_change(_: Optional[ft.RouteChangeEvent] = None) -> None:
        render_route(page.route or DEFAULT_ROUTE)

    def handle_view_pop(_: Optional[ft.ViewPopEvent] = None) -> None:
        if len(page.views) > 1:
            page.views.pop()
            top_view = page.views[-1]
            render_route(top_view.route or DEFAULT_ROUTE)
        else:
            render_route(DEFAULT_ROUTE)

    page.on_route_change = handle_route_change
    page.on_view_pop = handle_view_pop

    if service.is_authenticated:
        render_route(page.route or DEFAULT_ROUTE)
    else:
        render_route(ROUTE_LOGIN)
        _run_background_task(_restore_local_session)


if __name__ == "__main__":
    ft.run(main)
