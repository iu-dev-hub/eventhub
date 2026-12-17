import json

from flask import flash, g, redirect, render_template, request, session, url_for

from app.accounts.security import login_required
from app.core.db import get_db
from app.tickets import bp, services


@bp.route("/")
def index():
    event_id = request.args.get("event_id", type=int) or request.args.get("eventId", type=int)
    event = services.get_event_for_ticket_page(event_id) if event_id else None
    if event is not None and event["status"] != "published":
        event = None
    can_purchase = event["can_purchase"] if event else True
    return render_template("tickets/index.html", event=event, can_purchase=can_purchase, tickets=[])


@bp.route("/select/<int:event_id>")
def select_event(event_id: int):
    """Etkinlik detayından 'Bilet Al' bağlantısıyla ilgili etkinlik için bilet sayfasını açar."""
    event = services.get_event_for_ticket_page(event_id)
    if event is None:
        flash("Etkinlik bulunamadı.", "error")
        return (
            render_template("tickets/index.html", event=None, can_purchase=False, tickets=[]),
            404,
        )
    return render_template(
        "tickets/index.html",
        event=event,
        can_purchase=event["can_purchase"],
        tickets=[],
    )


@bp.route("/my-tickets")
def my_tickets():
    """Kullanıcının biletlerini listeler."""
    user_id = session.get("user_id") or request.args.get("user_id", type=int) or 1
    tickets = []
    if hasattr(services, "get_user_tickets"):
        tickets = services.get_user_tickets(user_id)
    else:
        db = get_db()
        rows = db.execute(
            "SELECT r.id, r.ticket_code, r.status, r.created_at, p.amount, p.seats "
            "FROM reservations r "
            "LEFT JOIN payments p ON r.payment_id = p.id "
            "WHERE r.user_id = ? "
            "ORDER BY r.id DESC",
            (user_id,),
        ).fetchall()
        for row in rows:
            seats_data = json.loads(row["seats"]) if row["seats"] else []
            tickets.append(
                {
                    "ticket_code": row["ticket_code"],
                    "status": row["status"],
                    "created_at": row["created_at"],
                    "amount": row["amount"],
                    "seats": seats_data,
                    "event_title": "EventHub Etkinliği",
                    "venue_name": "Ana Salon",
                }
            )
    return render_template("tickets/my_tickets.html", tickets=tickets)


@bp.post("/purchase")
def purchase():
    event_id = request.form.get("event_id", type=int)
    user_id = request.form.get("user_id", type=int)

    try:
        # Önce süresi dolmuş rezervasyonları temizle
        services.cancel_expired_reservations()

        services.expire_waitlist_offers(services.WAITLIST_OFFER_DURATION_MINUTES)

        # Yeni rezervasyon oluştur (15 dk)
        services.reserve_ticket(event_id, user_id)
        flash("Rezervasyonunuz oluşturuldu. 15 dakika içinde ödemeyi tamamlayın.", "success")
    except ValueError as error:
        flash(str(error), "error")

    return redirect(url_for("tickets.index"))


@bp.post("/<int:ticket_id>/cancel")
def cancel_ticket(ticket_id: int):
    """Bilet iptal isteğini işler."""
    try:
        services.cancel_ticket(ticket_id)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Biletiniz başarıyla iptal edildi.", "success")
    return redirect(url_for("tickets.index"))


@bp.post("/checkin")
def checkin_qr():
    """QR kod okutarak bilet doğrulama ve giriş kaydı oluşturur (BR-3.6, BR-3.7)."""
    if request.is_json:
        data = request.get_json(silent=True) or {}
        qr_code = str(data.get("qr_code") or data.get("qrCode") or "").strip()
    else:
        qr_code = str(request.form.get("qr_code") or "").strip()

    if not qr_code:
        if request.is_json:
            return {"success": False, "error": "QR kod gerekli."}, 400
        flash("QR kod gerekli.", "error")
        return redirect(url_for("tickets.my_tickets"))

    try:
        result = services.validate_and_use_ticket(qr_code)
    except ValueError as error:
        if request.is_json:
            return {"success": False, "error": str(error)}, 409
        flash(str(error), "error")
        return redirect(url_for("tickets.my_tickets"))

    if request.is_json:
        return {"success": True, "ticket": result}, 200
    flash("Bilet doğrulandı ve giriş onaylandı.", "success")
    return redirect(url_for("tickets.my_tickets"))


@bp.post("/waitlist")
def join_waitlist():
    """Bekleme listesine katılma isteğini işler (US #235)."""
    # Hem form hem JSON destekle
    if request.is_json:
        data = request.get_json(silent=True) or {}
        event_id = data.get("event_id")
        user_id = data.get("user_id") or 1
    else:
        event_id = request.form.get("event_id", type=int)
        user_id = request.form.get("user_id", type=int) or session.get("user_id")

    if not event_id or not user_id:
        if request.is_json:
            return {"error": "Eksik bilgi."}, 400
        flash("Eksik bilgi.", "error")
        return redirect(url_for("tickets.index"))

    try:
        services.join_waitlist(int(user_id), int(event_id))
        message = "Bekleme listesine başarıyla eklendiniz."
        if request.is_json:
            return {"message": message}, 201
        flash(message, "success")
    except ValueError as error:
        if request.is_json:
            return {"error": str(error)}, 409
        flash(str(error), "error")

    return redirect(url_for("tickets.index"))


@bp.get("/offers")
@login_required
def list_waitlist_offers():
    """BR-3.4: Oturum sahibinin aktif tekliflerini listeler."""
    services.expire_waitlist_offers(services.WAITLIST_OFFER_DURATION_MINUTES)

    offers = services.get_waitlist_offers(g.user_id)
    return {"offers": offers}, 200


@bp.post("/offers/<int:offer_id>/accept")
@login_required
def accept_offer(offer_id: int):
    """BR-3.4: Oturum sahibinin bekleme listesi teklifini kabul eder."""
    try:
        services.expire_waitlist_offers(services.WAITLIST_OFFER_DURATION_MINUTES)

        ticket_id = services.accept_waitlist_offer(
            offer_id,
            g.user_id,
        )
    except ValueError as error:
        return {"error": str(error)}, 409

    return {
        "message": "Teklif başarıyla kabul edildi.",
        "ticket_id": ticket_id,
    }, 200


@bp.post("/offers/<int:offer_id>/decline")
@login_required
def decline_offer(offer_id: int):
    """BR-3.4: Oturum sahibinin bekleme listesi teklifini reddeder."""
    try:
        services.expire_waitlist_offers(services.WAITLIST_OFFER_DURATION_MINUTES)

        services.decline_waitlist_offer(
            offer_id,
            g.user_id,
            services.WAITLIST_OFFER_DURATION_MINUTES,
        )
    except ValueError as error:
        return {"error": str(error)}, 409

    return {
        "message": "Teklif başarıyla reddedildi.",
    }, 200
