"""Koltuk kilitleme ve ödeme uç noktaları."""
import secrets
import sqlite3

from flask import current_app, jsonify, redirect, render_template, request, session, url_for

from app.payments import bp, services


def _get_seats(data):
    """Gövdeden koltuk listesini alır, geçersizse None döner."""
    seats = data.get("seats")
    if not isinstance(seats, list) or not seats:
        return None
    if not all(isinstance(s, str) for s in seats):
        return None
    return seats


@bp.post("/api/seats/lock")
def lock_seats():
    # silent=True: bozuk JSON gelirse hata fırlatmak yerine None döner
    data = request.get_json(silent=True) or {}
    seats = _get_seats(data)
    if seats is None:
        return jsonify({"success": False, "message": "seats listesi gerekli"}), 400

    event_id = data.get("eventId") or data.get("event_id") or services.DEFAULT_EVENT_ID
    ok, taken, expires = services.lock_seats(seats, event_id=event_id)
    if not ok:
        # Koltuk zaten kilitli veya dolu: 409 Conflict
        return jsonify(
            {
                "success": False,
                "message": "Koltuk(lar) zaten kilitli veya dolu",
                "seats": taken,
                "eventId": event_id,
            }
        ), 409

    return jsonify(
        {
            "success": True,
            "seats": seats,
            "eventId": event_id,
            "expiresAt": expires.isoformat(timespec="seconds"),
        }
    ), 200


@bp.post("/api/payment/pay")
def pay():
    data = request.get_json(silent=True) or {}
    card_number = str(data.get("cardNumber") or "")
    amount = data.get("amount")
    seats = _get_seats(data) or []
    event_id = data.get("eventId") or data.get("event_id") or services.DEFAULT_EVENT_ID
    user_id = data.get("userId") or data.get("user_id") or session.get("user_id")
    idempotency_key = data.get("idempotencyKey") or data.get("idempotency_key")

    client_id = request.remote_addr or "client"

    # Görev gereği başarısız ödeme de 200 döner, sonuç success alanındadır
    result = services.process_payment(
        card_number,
        amount,
        seats,
        event_id=event_id,
        user_id=user_id,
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
def unlock_seats():
    """Kilitli koltukları manuel olarak serbest bırakır."""
    data = request.get_json(silent=True) or {}
    seats = _get_seats(data)
    if seats is None:
        return jsonify({"success": False, "message": "seats listesi gerekli"}), 400

    event_id = data.get("eventId") or data.get("event_id") or services.DEFAULT_EVENT_ID
    ok, released = services.unlock_seats(seats, event_id=event_id)
    if not ok:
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


def _parse_selected_seats(args, sess) -> list[str]:
    """İstek parametrelerinden veya oturumdan seçili koltuk listesini çıkarır."""
    raw_values = args.getlist("seats")
    parsed: list[str] = []
    seen: set[str] = set()
    for item in raw_values:
        for part in str(item).split(","):
            code = part.strip()
            if code and code not in seen:
                seen.add(code)
                parsed.append(code)

    if parsed:
        return parsed

    session_seats = sess.get("selected_seats")
    if isinstance(session_seats, list):
        for item in session_seats:
            code = str(item).strip()
            if code and code not in seen:
                seen.add(code)
                parsed.append(code)
    return parsed


def _payment_csrf_token() -> str:
    """Oturuma bağlı ödeme API isteği belirteci üretir."""
    token = session.get("payment_csrf_token")
    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(24)
        session["payment_csrf_token"] = token
    return token


def _build_payment_context():
    """Ödeme sayfası şablonu için sipariş özeti ve oturum bağlamını oluşturur."""
    seats = _parse_selected_seats(request.args, session)
    event_id = request.args.get("event_id", type=int) or session.get("selected_event_id")
    event_title = request.args.get("event_title")
    event_datetime = request.args.get("event_date") or request.args.get("event_datetime")
    seat_price = request.args.get("price", type=float)
    summary = services.build_order_summary(
        seats=seats,
        event_id=event_id or services.DEFAULT_EVENT_ID,
        event_title=event_title,
        event_datetime=event_datetime,
        seat_price=seat_price,
    )
    return seats, summary


@bp.get("/odeme")
@bp.get("/odeme/")
def odeme_page():
    """Türkçe /odeme rotası; koltuk seçilmediyse koltuk seçim ekranına yönlendirir."""
    seats, summary = _build_payment_context()
    if not seats:
        return redirect(url_for("tickets.index"))
    return render_template(
        "payments/index.html",
        summary=summary,
        is_odeme_route=True,
        current_user_id=session.get("user_id"),
        payment_csrf_token=_payment_csrf_token(),
    )


@bp.get("/payments/")
def payment_page():
    """Ödeme sayfası (arayüz)."""
    _, summary = _build_payment_context()
    return render_template(
        "payments/index.html",
        summary=summary,
        is_odeme_route=False,
        current_user_id=session.get("user_id"),
        payment_csrf_token=_payment_csrf_token(),
    )



@bp.post("/api/tickets/cancel")
def cancel_ticket_with_refund():
    """BR-4.4: Katilimci bilet/rezervasyon iptali ve politika bazli iade."""
    from app.payments import refunds

    data = request.get_json(silent=True) or {}
    reservation_id = data.get("reservationId") or data.get("reservation_id")
    ticket_id = data.get("ticketId") or data.get("ticket_id")
    idempotency_key = data.get("idempotencyKey") or data.get("idempotency_key")
    user_id = session.get("user_id") or data.get("userId") or data.get("user_id")

    if reservation_id:
        result = refunds.refund_reservation(
            int(reservation_id),
            user_id=user_id,
            idempotency_key=idempotency_key,
        )
    elif ticket_id:
        result = refunds.refund_ticket(
            int(ticket_id),
            user_id=user_id,
            idempotency_key=idempotency_key,
        )
    else:
        return jsonify({"success": False, "message": "reservationId veya ticketId gerekli"}), 400

    status_code = {
        "not_found": 404,
        "forbidden": 403,
        "invalid": 400,
        "failed": 502,
    }.get(result.get("status"), 200)
    return jsonify(result), status_code


@bp.post("/api/events/<int:event_id>/refunds")
def trigger_event_refunds(event_id):
    """BR-4.5: Iptal edilen etkinligin odenmis biletleri icin toplu %100 iade."""
    from app.payments import refunds

    summary = refunds.process_event_cancellation_refunds(event_id)
    status_code = 200 if summary["failedCount"] == 0 else 207
    return jsonify({"success": summary["failedCount"] == 0, **summary}), status_code


@bp.get("/api/refunds")
def get_refunds():
    """Iade kayitlarini listeler."""
    from app.payments import refunds

    event_id = request.args.get("event_id", type=int)
    reservation_id = request.args.get("reservation_id", type=int)
    return jsonify(
        {"success": True, "refunds": refunds.list_refunds(event_id, reservation_id)}
    ), 200
