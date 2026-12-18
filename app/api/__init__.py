"""Mobile & REST API blueprint (/api).

İş kurallarını tekrarlamadan doğrudan Accounts, Events ve Tickets servislerine delege eder (BR-5).
"""

from flask import Blueprint, g, jsonify, request, session

from app.accounts import services as accounts_services
from app.accounts.security import login_required, role_required
from app.core.db import get_db
from app.events import services as events_services
from app.tickets import services as tickets_services

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.get("/health")
def api_health():
    """API sağlık kontrolü."""
    return jsonify({"status": "ok"}), 200


@bp.post("/auth/login")
def api_login():
    """Mobil istemci giriş uç noktası; Accounts servisine delege eder."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip()
    password = str(data.get("password") or "")
    if not email or not password:
        return jsonify({"error": "E-posta ve şifre zorunludur."}), 400

    try:
        user = accounts_services.authenticate_user(email, password)
    except ValueError as error:
        return jsonify({"error": str(error)}), 401

    session.clear()
    session["user_id"] = user["id"]
    session["user_email"] = user["email"]
    session["user_role"] = user["role"]
    full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()
    session["user_name"] = full_name or user["email"]
    return jsonify({"message": "Giriş başarılı.", "user": user}), 200


@bp.post("/auth/register")
def api_register():
    """Mobil istemci kayıt uç noktası; Accounts servisine delege eder."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip()
    password = str(data.get("password") or "")
    first_name = str(data.get("first_name") or "").strip()
    last_name = str(data.get("last_name") or "").strip()
    role = str(data.get("role") or "participant").strip()
    if role == "admin":
        return jsonify({"error": "Admin rolüyle kayıt olunamaz."}), 403

    try:
        user = accounts_services.register_user(
            email=email,
            password=password,
            role=role,
            first_name=first_name,
            last_name=last_name,
            is_student=bool(data.get("is_student", False)),
            student_number=data.get("student_number"),
        )
    except accounts_services.DuplicateEmailError as error:
        return jsonify({"error": str(error)}), 409
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    return jsonify({"message": "Kayıt başarılı.", "user": user}), 201


@bp.get("/events")
def api_events_list():
    """Yayındaki etkinlikleri listeler; Events search_events servisine delege eder (BR-5.1)."""
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    date = request.args.get("date", "").strip()
    user_id = session.get("user_id")
    user_role = session.get("user_role")
    events = events_services.search_events(
        get_db(),
        q=q,
        category=category,
        date=date,
        user_id=user_id,
        user_role=user_role,
    )
    return jsonify({"events": events}), 200


@bp.get("/events/<int:event_id>/tickets")
def api_event_tickets(event_id: int):
    """Belirli bir etkinliğin gerçek veritabanındaki bilet ve kalan kontenjan bilgisini döner."""
    db = get_db()
    event_row = db.execute("SELECT id, capacity FROM events WHERE id = ?", (event_id,)).fetchone()
    if event_row is None:
        return jsonify({"error": "Etkinlik bulunamadı."}), 404

    rows = db.execute(
        "SELECT id, event_id, user_id, status, qr_code, created_at "
        "FROM tickets WHERE event_id = ? ORDER BY id DESC",
        (event_id,),
    ).fetchall()
    tickets = [dict(r) for r in rows]
    remaining = tickets_services.get_remaining_capacity(event_id)
    return jsonify(
        {
            "event_id": event_id,
            "capacity": int(event_row["capacity"]),
            "remaining_capacity": remaining,
            "tickets": tickets,
        }
    ), 200


@bp.get("/venues")
def api_venues_list():
    """Tüm salonları Events servisinden döner (BR-2.1)."""
    venues = [dict(v) for v in events_services.get_all_venues()]
    return jsonify({"venues": venues}), 200


@bp.post("/venues")
@role_required("admin")
def api_venues_create():
    """Yalnızca yönetici yetkisiyle yeni salon ekler (BR-2.1)."""
    data = request.get_json(silent=True) or {}
    ok, venue, errors = events_services.create_venue(
        get_db(),
        data.get("name"),
        data.get("address"),
        data.get("capacity"),
    )
    if not ok:
        status = 409 if any("zaten mevcut" in e.lower() for e in errors) else 400
        return jsonify({"error": errors[0], "errors": errors}), status
    return jsonify({"message": "Salon eklendi.", "venue": venue}), 201


@bp.get("/tickets")
@login_required
def api_user_tickets():
    """Oturumdaki kullanıcının veritabanındaki biletlerini etkinlik/salon bilgisiyle döner."""
    db = get_db()
    rows = db.execute(
        """
        SELECT t.id, t.event_id, t.user_id, t.status, t.qr_code, t.created_at,
               e.title AS event_title, e.category AS event_category,
               e.start_time AS event_start_time, e.price AS price,
               COALESCE(v.name, 'Belirtilmedi') AS venue_name
        FROM tickets t
        LEFT JOIN events e ON t.event_id = e.id
        LEFT JOIN venues v ON e.venue_id = v.id
        WHERE t.user_id = ?
        ORDER BY t.id DESC
        """,
        (g.user_id,),
    ).fetchall()
    return jsonify({"success": True, "tickets": [dict(r) for r in rows]}), 200


@bp.post("/tickets/free")
@login_required
def api_create_free_tickets():
    """Ücretsiz etkinlikler için doğrudan gerçek veritabanında paid bilet + QR üretir (BR-4.6)."""
    import secrets

    data = request.get_json(silent=True) or {}
    event_id = data.get("event_id") or data.get("eventId")
    quantity = int(data.get("quantity") or 1)
    if not event_id or quantity < 1:
        return jsonify({"success": False, "error": "Geçersiz etkinlik veya bilet adedi."}), 400

    db = get_db()
    ev = db.execute(
        "SELECT id, price, status FROM events WHERE id = ?", (int(event_id),)
    ).fetchone()
    if ev is None or ev["status"] != "published":
        return jsonify({"success": False, "error": "Yayında etkinlik bulunamadı."}), 404
    if float(ev["price"]) > 0:
        return jsonify(
            {"success": False, "error": "Bu etkinlik ücretlidir; ödeme gereklidir."}
        ), 400

    qr_codes = []
    ticket_ids = []
    try:
        for _ in range(quantity):
            t_id = tickets_services.purchase_ticket(int(event_id), g.user_id)
            qr_code = f"FREE-{int(event_id)}-{t_id}-{secrets.token_hex(3).upper()}"
            db.execute("UPDATE tickets SET qr_code = ? WHERE id = ?", (qr_code, t_id))
            ticket_ids.append(t_id)
            qr_codes.append(qr_code)
        db.commit()
    except ValueError as error:
        return jsonify({"success": False, "error": str(error)}), 409

    return jsonify(
        {
            "success": True,
            "message": "Ücretsiz biletiniz oluşturuldu.",
            "ticket_ids": ticket_ids,
            "qr_codes": qr_codes,
        }
    ), 201


@bp.post("/tickets/<int:ticket_id>/cancel")
@login_required
def api_cancel_ticket(ticket_id: int):
    """Oturumdaki kullanıcının biletini veritabanında iptal eder (BR-3.4, BR-4.4)."""
    db = get_db()
    row = db.execute(
        "SELECT id, user_id, status FROM tickets WHERE id = ?", (ticket_id,)
    ).fetchone()
    if row is None:
        return jsonify({"success": False, "error": "Bilet bulunamadı."}), 404
    if row["user_id"] != g.user_id and g.user_role != "admin":
        return jsonify({"success": False, "error": "Bu bileti iptal etme yetkiniz yok."}), 403

    try:
        tickets_services.cancel_ticket(ticket_id)
    except ValueError as error:
        return jsonify({"success": False, "error": str(error)}), 409

    return jsonify(
        {
            "success": True,
            "ticket_id": ticket_id,
            "status": "cancelled",
            "message": "Biletiniz iptal edildi.",
        }
    ), 200


@bp.get("/admin/organizers")
@role_required("admin")
def api_admin_organizers():
    """Onay bekleyen ve onaylı organizatör listesini döner (BR-1.5)."""
    pending = accounts_services.list_pending_organizers()
    approved = accounts_services.list_approved_organizers()
    return jsonify({"pending": pending, "approved": approved}), 200


@bp.post("/admin/organizers/<int:user_id>/approve")
@role_required("admin")
def api_admin_approve_organizer(user_id: int):
    """Organizatör hesabını yönetici onayıyla aktifleştirir (BR-1.5)."""
    db = get_db()
    try:
        changed = accounts_services.approve_organizer(user_id, g.user_id)
        db.commit()
    except PermissionError as error:
        db.rollback()
        return jsonify({"success": False, "error": str(error)}), 403
    except LookupError as error:
        db.rollback()
        return jsonify({"success": False, "error": str(error)}), 404
    return jsonify({"success": True, "changed": changed, "user_id": user_id}), 200


@bp.post("/admin/organizers/<int:user_id>/revoke")
@role_required("admin")
def api_admin_revoke_organizer(user_id: int):
    """Organizatör hesabının onayını kaldırır (BR-1.5)."""
    db = get_db()
    try:
        changed = accounts_services.revoke_organizer(user_id, g.user_id)
        db.commit()
    except PermissionError as error:
        db.rollback()
        return jsonify({"success": False, "error": str(error)}), 403
    except LookupError as error:
        db.rollback()
        return jsonify({"success": False, "error": str(error)}), 404
    return jsonify({"success": True, "changed": changed, "user_id": user_id}), 200
