"""Koltuk kilitleme ve ödeme uç noktaları."""

import sqlite3

from flask import current_app, g, jsonify, render_template, request, session

from app.accounts.security import login_required
from app.payments import bp, services


def _get_seats(data):
    """Gövdeden koltuk listesini alır, geçersizse None döner."""
    seats = data.get("seats")
    if not isinstance(seats, list) or not seats:
        return None
    if not all(isinstance(s, str) and s.strip() for s in seats):
        return None
    return [s.strip() for s in seats]


def _get_event_id(data):
    """Validate the event ID; use the default when omitted."""
    value = data.get("eventId", data.get("event_id"))

    if value is None:
        return services.DEFAULT_EVENT_ID

    if isinstance(value, bool):
        return None

    try:
        event_id = int(value)
    except (TypeError, ValueError):
        return None

    if event_id <= 0 or str(event_id) != str(value).strip():
        return None

    return event_id


@bp.post("/api/seats/lock")
@login_required
def lock_seats():
    # silent=True: bozuk JSON gelirse hata fırlatmak yerine None döner
    data = request.get_json(silent=True) or {}
    seats = _get_seats(data)
    if seats is None:
        return jsonify({"success": False, "message": "seats listesi gerekli"}), 400

    event_id = _get_event_id(data)
    if event_id is None:
        return jsonify(
            {"success": False, "message": "\u0047e\u00e7ersiz etkinlik kimli\u011fi"}
        ), 400
    ok, taken, expires = services.lock_seats(seats, event_id=event_id, user_id=g.user_id)
    if not ok:
        # Koltuk zaten kilitli veya dolu: 409 Conflict
        return jsonify(
            {
                "success": False,
                "message": "Koltuk(lar) zaten kilitli veya dolu",
                "seats": taken,
            }
        ), 409

    return jsonify(
        {
            "success": True,
            "seats": seats,
            "expiresAt": expires.isoformat(timespec="seconds"),
        }
    ), 200


@bp.post("/api/payment/pay")
@login_required
def pay():
    data = request.get_json(silent=True) or {}
    card_number = str(data.get("cardNumber") or "")
    amount = data.get("amount")
    seats = _get_seats(data) or []
    event_id = _get_event_id(data)
    if event_id is None:
        return jsonify(
            {"success": False, "message": "\u0047e\u00e7ersiz etkinlik kimli\u011fi"}
        ), 400
    idempotency_key = data.get("idempotencyKey") or data.get("idempotency_key")

    client_id = request.remote_addr or "client"

    # Görev gereği başarısız ödeme de 200 döner, sonuç success alanındadır
    result = services.process_payment(
        card_number,
        amount,
        seats,
        event_id=event_id,
        user_id=g.user_id,
        idempotency_key=idempotency_key,
        client_id=client_id,
    )
    return jsonify(result), 200


@bp.get("/api/seats/status")
def seats_status():
    """Koltukların güncel kilit ve satış durumunu döner."""
    event_id = request.args.get("event_id", default=services.DEFAULT_EVENT_ID, type=int)
    seats_param = request.args.get("seats")
    seats = None
    if seats_param:
        seats = [s.strip() for s in seats_param.split(",") if s.strip()]
    elif request.args.getlist("seats"):
        seats = request.args.getlist("seats")

    if not seats and request.is_json:
        data = request.get_json(silent=True) or {}
        seats = data.get("seats")
        if "event_id" in data:
            event_id = data.get("event_id")

    status_list = services.get_seats_status(seats=seats, event_id=event_id)
    return jsonify(
        {
            "success": True,
            "event_id": event_id,
            "seats": status_list,
        }
    ), 200


@bp.post("/api/seats/unlock")
@login_required
def unlock_seats():
    """Kilitli koltukları yalnızca kilitleyen kullanıcı için serbest bırakır."""
    data = request.get_json(silent=True) or {}
    seats = _get_seats(data)
    if seats is None:
        return jsonify({"success": False, "message": "seats listesi gerekli"}), 400

    event_id = _get_event_id(data)
    if event_id is None:
        return jsonify(
            {"success": False, "message": "\u0047e\u00e7ersiz etkinlik kimli\u011fi"}
        ), 400
    ok, released, reason = services.unlock_seats_with_status(
        seats, event_id=event_id, user_id=g.user_id
    )
    if not ok:
        if reason == "forbidden":
            return jsonify(
                {
                    "success": False,
                    "message": "Başka bir kullanıcı tarafından kilitlenmiş koltuğu açamazsınız",
                    "released": [],
                }
            ), 403
        return jsonify(
            {
                "success": False,
                "message": "Serbest bırakılacak kilitli koltuk bulunamadı",
                "released": [],
            }
        ), 409

    return jsonify(
        {
            "success": True,
            "message": "Koltuk kilidi kaldırıldı",
            "released": released,
        }
    ), 200


@bp.get("/api/tickets/my-tickets")
def my_tickets_api():
    """Kullanıcının biletlerini JSON olarak döner."""
    user_id = session.get("user_id") or request.args.get("user_id", type=int) or 1
    tickets = services.get_user_tickets(user_id)
    return jsonify({"success": True, "tickets": tickets}), 200


@bp.errorhandler(sqlite3.Error)
def handle_database_error(error):
    # Ayrıntı kullanıcıya gösterilmez (güvenlik), sunucu loguna yazılır
    current_app.logger.error("Veritabanı hatası: %s", error)
    return jsonify(
        {
            "success": False,
            "message": "Veritabanı hatası, lütfen tekrar deneyin.",
        }
    ), 500


@bp.get("/payments/")
def payment_page():
    """Ödeme sayfası (arayüz)."""
    return render_template("payments/index.html")
