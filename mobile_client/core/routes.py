"""Route definitions and navigation mapping for the mobile client (TG-160..TG-254).

Bu modül flet içe aktarmaz; böylece gezinme mantığı CI'da flet kurulmadan
test edilebilir (mobile_client/README.md - test edilebilirlik kuralı).
"""

ROUTE_EVENTS = "/"
ROUTE_TICKETS = "/tickets"
ROUTE_PROFILE = "/profile"
ROUTE_LOGIN = "/login"
ROUTE_REGISTER = "/register"
ROUTE_EVENT_DETAIL = "/event-detail"
ROUTE_PAYMENT = "/payment"
ROUTE_PAYMENT_SUCCESS = "/payment-success"
ROUTE_TICKET_DETAIL = "/ticket-detail"
ROUTE_ADMIN_ADD_VENUE = "/admin/add-venue"
ROUTE_ADMIN_ORGANIZERS = "/admin/organizers"

# Alt gezinme çubuğundaki sekme sırası (BottomNavBar ile aynı sırada olmalıdır).
NAV_ROUTES = (ROUTE_EVENTS, ROUTE_TICKETS, ROUTE_PROFILE)
AUTH_ROUTES = (ROUTE_LOGIN, ROUTE_REGISTER)
DETAIL_FLOW_ROUTES = (
    ROUTE_EVENT_DETAIL,
    ROUTE_PAYMENT,
    ROUTE_PAYMENT_SUCCESS,
    ROUTE_TICKET_DETAIL,
)
ADMIN_ROUTES = (ROUTE_ADMIN_ADD_VENUE, ROUTE_ADMIN_ORGANIZERS)
VALID_ROUTES = (*NAV_ROUTES, *AUTH_ROUTES, *DETAIL_FLOW_ROUTES, *ADMIN_ROUTES)

DEFAULT_ROUTE = ROUTE_EVENTS


def is_auth_route(route: str) -> bool:
    """Rota kimlik doğrulama ekranlarından biriyse True döndürür."""
    return route in AUTH_ROUTES


def is_admin_route(route: str) -> bool:
    """Rota yalnızca yöneticiye (admin) açık ekranlardan biriyse True döndürür."""
    return route in ADMIN_ROUTES


def index_for_route(route: str) -> int:
    """Rotaya karşılık gelen sekme sırasını döndürür; bilinmeyen rota için 0."""
    if route in NAV_ROUTES:
        return NAV_ROUTES.index(route)
    return 0


def route_for_index(index: int) -> str:
    """Sekme sırasına karşılık gelen rotayı döndürür; geçersiz sıra için varsayılan rota."""
    if 0 <= index < len(NAV_ROUTES):
        return NAV_ROUTES[index]
    return DEFAULT_ROUTE


def normalize_route(route: str) -> str:
    """Bilinmeyen veya boş rotaları varsayılan rotaya yönlendirir."""
    if route in VALID_ROUTES:
        return route
    return DEFAULT_ROUTE
