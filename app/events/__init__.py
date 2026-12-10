from datetime import datetime

from flask import Blueprint

bp = Blueprint("events", __name__, url_prefix="/events")

@bp.app_template_filter("event_datetime")
def format_event_datetime(value):
    """ISO tarihini yalnızca arayüzde gg.aa.yyyy ss:dd biçiminde gösterir."""
    if value is None or str(value).strip() == "":
        return "Belirtilmedi"
    try:
        return datetime.fromisoformat(str(value)).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return str(value)


# Ruff'ın E402 ve F401 uyarılarını susturmak için # noqa kullanıyoruz
from app.events import routes  # noqa: E402, F401
