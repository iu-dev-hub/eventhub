from functools import wraps

from flask import (
    flash,
    g,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.routing import BuildError

from app.accounts.security import role_required
from app.core.db import get_db
from app.events import bp, services


def _events_html_role_required(*roles):
    """Events HTML GET ekranlarinda rol hatalarini kullanici dostu goster.

    Ortak Accounts role_required aynen kullanilir; JSON ve POST sozlesmesi korunur.
    """

    def decorator(view):
        protected_view = role_required(*roles)(view)

        @wraps(view)
        def wrapped(*args, **kwargs):
            response = protected_view(*args, **kwargs)
            if request.method == "GET" and _wants_html():
                normalized = make_response(response)
                if normalized.status_code in (401, 403) and normalized.is_json:
                    payload = normalized.get_json(silent=True) or {}
                    message = payload.get("error", "Bu sayfaya erişim yetkiniz bulunmuyor.")
                    return render_template(
                        "events/forbidden.html",
                        message=message,
                        error_code=normalized.status_code,
                    ), normalized.status_code
            return response

        return wrapped

    return decorator


@bp.route("/")
def index():
    user_id = session.get("user_id")
    user_role = session.get("user_role")
    db = get_db()

    search_q = request.args.get("q", "").strip()
    search_category = request.args.get("category", "").strip()
    search_date = request.args.get("date", "").strip()

    # Kategorileri sadece kullanıcının görebildiği etkinliklerden üret.
    all_visible_events = services.search_events(db, user_id=user_id, user_role=user_role)
    search_categories = sorted(
        {event["category"] for event in all_visible_events if event.get("category")}
    )

    if search_q or search_category or search_date:
        events = services.search_events(
            db,
            q=search_q,
            category=search_category,
            date=search_date,
            user_id=user_id,
            user_role=user_role,
        )
    else:
        events = all_visible_events

    can_create_event = user_role == "organizer" and services.is_approved_organizer(user_id, db)
    deletable_event_ids = (
        {
            event["id"]
            for event in events
            if event["status"] == "draft"
            and event["organizer_id"] == user_id
            and services.can_safely_delete_event(db, event["id"])
        }
        if can_create_event
        else set()
    )

    return render_template(
        "events/index.html",
        events=events,
        current_user_id=user_id,
        user_role=user_role,
        search_q=search_q,
        search_category=search_category,
        search_date=search_date,
        search_categories=search_categories,
        can_create_event=can_create_event,
        deletable_event_ids=deletable_event_ids,
    )


def _forbidden_unless_approved_organizer(action="oluşturmak"):
    """BR-1.5: Onaysız organizatöre isteğe göre HTML veya JSON 403 döndür."""
    if not services.is_approved_organizer(g.user_id, get_db()):
        message = f"Etkinlik {action} için yönetici onaylı organizatör olmalısınız."

        if _wants_html():
            return render_template("events/forbidden.html", message=message), 403

        return jsonify({"error": message}), 403

    return None


# Trailing slash desteği eklendi.
@bp.route("/create", methods=["GET", "POST"], strict_slashes=False)
@_events_html_role_required("organizer")
def create():
    """Taslak etkinlik formu (TG-119) ve kaydı (TG-118, TG-121). BR-1.5, BR-2.2, BR-2.3."""
    denied = _forbidden_unless_approved_organizer()

    if denied:
        return denied

    if request.method == "POST":
        try:
            # organizer_id istekten değil oturumdan alınır (g.user_id).
            is_valid, event, messages = services.create_draft_event(
                get_db(),
                g.user_id,
                request.form.get("title", ""),
                request.form.get("category", ""),
                "",
                request.form.get("start_time", ""),
                request.form.get("end_time", ""),
                request.form.get("capacity", ""),
                request.form.get("price", ""),
                venue_id=request.form.get("venue_id", ""),
            )
        except services.EventPermissionError as exc:
            return jsonify({"error": str(exc)}), 403

        if is_valid:
            flash(f"Taslak etkinlik kaydedildi. (Etkinlik No: {event['id']})", "success")
            return redirect(url_for("events.index"))

        for message in messages:
            flash(message, "error")

        return redirect(url_for("events.create"))

    return render_template("events/create.html", venues=services.get_all_venues())


@bp.route("/<int:event_id>/edit", methods=["GET", "POST"], strict_slashes=False)
@_events_html_role_required("organizer")
def edit_event(event_id):
    """Onaylı etkinlik sahibinin taslak etkinliğini düzenlemesi (BR-1.5, BR-2.2–2.4)."""
    denied = _forbidden_unless_approved_organizer("düzenlemek")
    if denied:
        return denied

    db = get_db()
    is_html = _wants_html()
    event = services.get_event(db, event_id)

    if event is None:
        if is_html:
            return render_template("events/not_found.html"), 404
        return jsonify({"error": "Etkinlik bulunamadı."}), 404

    if event["organizer_id"] != g.user_id:
        message = (
            "Etkinliği düzenlemek için yönetici onaylı etkinlik sahibi organizatör olmalısınız."
        )
        if is_html:
            return render_template("events/forbidden.html", message=message, error_code=403), 403
        return jsonify({"error": message}), 403

    if event["status"] != "draft":
        message = (
            "İptal edilmiş etkinlikler düzenlenemez."
            if event["status"] == "cancelled"
            else "Yayınlanmış etkinlikler PO onayı olmadan düzenlenemez."
        )
        if is_html:
            flash(message, "error")
            return redirect(url_for("events.event_detail", event_id=event_id))
        return jsonify({"error": message}), 409

    if request.method == "POST":
        data = request.get_json(silent=True) if request.is_json else request.form
        try:
            ok, updated, errors = services.update_draft_event(
                db,
                event_id,
                g.user_id,
                data.get("title", ""),
                data.get("category", ""),
                data.get("start_time", ""),
                data.get("end_time", ""),
                data.get("capacity", ""),
                data.get("price", ""),
                venue_id=data.get("venue_id", ""),
            )
        except services.EventPermissionError as exc:
            if is_html:
                return render_template(
                    "events/forbidden.html", message=str(exc), error_code=403
                ), 403
            return jsonify({"error": str(exc)}), 403

        if ok:
            msg = "Etkinlik bilgileri başarıyla güncellendi."
            if is_html:
                flash(msg, "success")
                return redirect(url_for("events.event_detail", event_id=event_id))
            return jsonify({"message": msg, "event": updated}), 200

        if is_html:
            for err in errors:
                flash(err, "error")
            return redirect(url_for("events.edit_event", event_id=event_id))

        status_code = (
            409
            if any(
                "başka bir etkinlik var" in e.lower()
                or "iptal edilmiş" in e.lower()
                or "yayınlanmış" in e.lower()
                for e in errors
            )
            else 400
        )
        return jsonify({"error": errors[0], "errors": errors}), status_code

    return render_template(
        "events/edit.html",
        event=event,
        venues=services.get_all_venues(),
    )


@bp.route("/<int:event_id>", methods=["GET"])
def event_detail(event_id):
    """Etkinlik detayını rol bazlı görünürlük ve içerik pazarlığıyla HTML/JSON döner (TG-193)."""
    user_id = session.get("user_id")
    user_role = session.get("user_role")

    event = services.get_event_detail(
        get_db(),
        event_id,
        user_id=user_id,
        user_role=user_role,
    )

    is_html = _wants_html()

    if event is None:
        if is_html:
            return render_template("events/not_found.html"), 404

        return jsonify({"error": "Etkinlik bulunamadı."}), 404

    if is_html:
        can_publish_event = (
            event["status"] == "draft"
            and user_role == "organizer"
            and isinstance(user_id, int)
            and not isinstance(user_id, bool)
            and event["organizer_id"] == user_id
            and services.is_approved_organizer(user_id, get_db())
        )
        # Arayüzdeki buton yalnızca güncel onayı bulunan etkinlik sahibine görünür.
        # Asıl yetki kontrolü yine POST /cancel endpoint'inde yapılır.
        can_cancel_event = (
            event["status"] == "published"
            and user_role == "organizer"
            and isinstance(user_id, int)
            and not isinstance(user_id, bool)
            and event["organizer_id"] == user_id
            and services.is_approved_organizer(user_id, get_db())
        )
        can_delete_event = (
            event["status"] in ("draft", "published")
            and user_role == "organizer"
            and isinstance(user_id, int)
            and not isinstance(user_id, bool)
            and event["organizer_id"] == user_id
            and services.is_approved_organizer(user_id, get_db())
            and services.can_safely_delete_event(get_db(), event["id"])
        )
        purchase_state = services.get_event_ticket_purchase_state(get_db(), event)
        purchase_url = None
        if event["status"] == "published":
            try:
                purchase_url = url_for("tickets.index", event_id=event["id"])
            except BuildError:
                purchase_url = None
            if purchase_url is None and purchase_state["can_buy"]:
                purchase_state["can_buy"] = False
                purchase_state["notice"] = "Bilet satın alma sayfası şu anda kullanılamıyor."
        purchase_state["url"] = purchase_url

        return (
            render_template(
                "events/detail.html",
                event=event,
                user_role=user_role,
                current_user_id=user_id,
                can_cancel_event=can_cancel_event,
                can_publish_event=can_publish_event,
                can_edit_event=can_publish_event,
                can_delete_event=can_delete_event,
                purchase_state=purchase_state,
            ),
            200,
        )

    return jsonify(event), 200


def _wants_html():
    """İsteğin HTML yanıtı mı yoksa JSON yanıtı mı tercih ettiğini belirler."""
    if not request.headers.get("Accept", "").strip():
        return False

    accept = request.accept_mimetypes
    html_q = max(
        accept.quality("text/html"),
        accept.quality("application/xhtml+xml"),
    )
    json_q = accept.quality("application/json")

    if html_q <= 0:
        return False

    if html_q != json_q:
        return html_q > json_q

    # Eşit q değerinde medya türü özgüllüğünü Werkzeug belirler.
    # Aynı özgüllükte JSON ilk sırada olduğu için varsayılan JSON kalır.
    best = accept.best_match(["application/json", "text/html", "application/xhtml+xml"])

    return best in ("text/html", "application/xhtml+xml")


@bp.route("/<int:event_id>/publish", methods=["POST"])
@role_required("organizer")
def publish(event_id):
    """Taslak etkinliği yayınlar (TG-174, PB-04; BR-1.5, BR-2.2, BR-2.3, BR-2.4)."""
    is_html = _wants_html()
    db = get_db()

    try:
        ok, event, errors = services.publish_event(db, event_id, g.user_id)
    except services.EventPermissionError as exc:
        if is_html:
            flash(str(exc), "error")
            return redirect(url_for("events.index"))

        return jsonify({"error": str(exc)}), 403

    if not ok:
        if errors and errors[0] == "Etkinlik bulunamadı.":
            if is_html:
                flash(errors[0], "error")
                return redirect(url_for("events.index"))

            return jsonify({"error": errors[0], "errors": errors}), 404

        status_code = (
            409
            if any(
                "başka bir etkinlik var" in e.lower()
                or "çakış" in e.lower()
                or "zaten yayınlanmış" in e.lower()
                or "yalnızca taslak" in e.lower()
                for e in errors
            )
            else 400
        )

        if is_html:
            for err in errors:
                flash(err, "error")

            return redirect(
                url_for("events.event_detail", event_id=event_id)
                if services.get_event(db, event_id)
                else url_for("events.index")
            )

        return jsonify({"error": errors[0], "errors": errors}), status_code

    msg = f"Etkinlik başarıyla yayınlandı. (Etkinlik No: {event['id']})"

    flash(msg, "success")

    if is_html:
        return redirect(url_for("events.index"))

    return jsonify({"message": msg, "event": event}), 200


# BR-2.7: Etkinlik iptal endpoint'i. Şema desteği yoksa servis güvenli şekilde reddeder.
@bp.route("/<int:event_id>/cancel", methods=["POST"])
@role_required("organizer")
def cancel(event_id):
    """Yalnızca onaylı etkinlik sahibi iptal edebilir; bilet kayıtları korunur."""
    from app.events.cancellation import cancel_event

    is_html = _wants_html()
    try:
        ok, event, errors = cancel_event(get_db(), event_id, g.user_id)
    except services.EventPermissionError as exc:
        if is_html:
            flash(str(exc), "error")
            return redirect(url_for("events.index"))
        return jsonify({"error": str(exc)}), 403

    if not ok:
        message = errors[0]
        if message == "Etkinlik bulunamadı.":
            status = 404
        elif "şema" in message.lower() or "veritabanı hatası" in message.lower():
            status = 503
        elif "zaten iptal" in message.lower() or "yalnızca yayınlanmış" in message.lower():
            status = 409
        else:
            status = 400
        if is_html:
            flash(message, "error")
            return redirect(url_for("events.index"))
        return jsonify({"error": message, "errors": errors}), status

    message = f"Etkinlik iptal edildi. (Etkinlik No: {event['id']})"
    if is_html:
        flash(message, "success")
        return redirect(url_for("events.index"))
    from app.payments.refunds import process_event_cancellation_refunds

    refund_summary = process_event_cancellation_refunds(event_id)
    return jsonify({"message": message, "event": event, "refund_summary": refund_summary}), 200


# BR-2.7: Biletsiz, rezervasyonsuz ve ödeme ilişkisi olmayan etkinliğin güvenli silinmesi.
@bp.route("/<int:event_id>/delete", methods=["POST"], strict_slashes=False)
@role_required("organizer")
def delete_event(event_id):
    """Yalnızca onaylı etkinlik sahibi, biletsiz/rezervasyonsuz etkinliği silebilir (BR-2.7)."""
    db = get_db()
    is_html = _wants_html()

    try:
        ok, errors = services.delete_event(db, event_id, g.user_id)
    except services.EventPermissionError as exc:
        if is_html:
            flash(str(exc), "error")
            return redirect(url_for("events.index"))
        return jsonify({"error": str(exc)}), 403

    if not ok:
        message = errors[0]
        if message == "Etkinlik bulunamadı.":
            status = 404
        elif "veritabanı hatası" in message.lower():
            status = 503
        elif "silinemez" in message.lower() or "durumu değişti" in message.lower():
            status = 409
        else:
            status = 400

        if is_html:
            flash(message, "error")
            return redirect(
                url_for("events.event_detail", event_id=event_id)
                if services.get_event(db, event_id)
                else url_for("events.index")
            )
        return jsonify({"error": message, "errors": errors}), status

    message = f"Etkinlik başarıyla silindi. (Etkinlik No: {event_id})"
    if is_html:
        flash(message, "success")
        return redirect(url_for("events.index"))
    return jsonify({"message": message}), 200


def _is_current_admin(db, user_id, user_role) -> bool:
    """Kullanıcının hem oturumda hem veritabanında güncel admin olduğunu doğrular."""
    return (
        user_role == "admin"
        and isinstance(user_id, int)
        and not isinstance(user_id, bool)
        and db.execute(
            "SELECT 1 FROM users WHERE id = ? AND role = 'admin'",
            (user_id,),
        ).fetchone()
        is not None
    )


# Salon listeleme: /events/venues ve /events/venues/ desteklenir.
@bp.route("/venues", methods=["GET"], strict_slashes=False)
def venues_list_ui():
    """Salonları listele; ekleme/düzenleme butonunu yalnızca gerçek admine göster."""
    venues_list = services.get_all_venues()
    user_id = session.get("user_id")
    db = get_db()
    can_create_venue = _is_current_admin(db, user_id, session.get("user_role"))

    return render_template(
        "events/venues.html",
        venues=venues_list,
        can_create_venue=can_create_venue,
    )


# Salon API: GET ve POST rotalarının slash davranışı uyumlu.
@bp.route("/venues", methods=["POST"], strict_slashes=False)
@role_required("admin")
def create_venue_api():
    """Emircan'ın geliştirdiği salon oluşturma API'si (BR-2.1). Yalnızca admin."""
    data = request.get_json(silent=True) or request.form

    ok, venue, errors = services.create_venue(
        get_db(),
        data.get("name"),
        data.get("address"),
        data.get("capacity"),
    )

    if ok:
        return jsonify(venue), 201

    status = 409 if errors == ["Bu isimde bir salon zaten mevcut."] else 400

    return jsonify({"error": errors[0], "errors": errors}), status


# Salon oluşturma sayfası: iki adres biçimini de kabul eder.
@bp.route("/venues/create", methods=["GET", "POST"], strict_slashes=False)
@_events_html_role_required("admin")
def create_venue_ui():
    """Yeni salon oluşturma UI sayfası ve formu."""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        address = request.form.get("address", "").strip()
        capacity = request.form.get("capacity", "")

        if not name or not address or not capacity:
            flash(
                "Lütfen salon adı, adresi ve kapasitesi alanlarını eksiksiz doldurun.",
                "error",
            )
            return redirect(url_for("events.create_venue_ui"))

        try:
            capacity_val = int(capacity)

            if capacity_val < 1:
                raise ValueError

        except ValueError:
            # Emircan'ın isteğine göre hata mesajı güncellendi.
            flash(
                "Kapasite en az 1 olan geçerli bir tam sayı olmalıdır.",
                "error",
            )
            return redirect(url_for("events.create_venue_ui"))

        ok, venue_or_error, errors = services.create_venue(
            get_db(),
            name,
            address,
            capacity_val,
        )

        if ok:
            flash("Salon başarıyla kaydedildi.", "success")
            return redirect(url_for("events.venues_list_ui"))

        # Hata mesajını göster.
        error_msg = errors[0] if errors else "Bir hata oluştu."
        flash(error_msg, "error")

        return redirect(url_for("events.create_venue_ui"))

    return render_template("events/create_venue.html")


@bp.route("/venues/<int:venue_id>/edit", methods=["GET", "POST"], strict_slashes=False)
@_events_html_role_required("admin")
def edit_venue_ui(venue_id):
    """Mevcut salonu düzenleme ekranı ve güncelleme işlemi (BR-2.1, BR-2.3)."""
    db = get_db()
    is_html = _wants_html()

    if not _is_current_admin(db, g.user_id, session.get("user_role")):
        message = "Salon düzenlemek için güncel yönetici yetkisine sahip olmalısınız."
        if is_html:
            return render_template("events/forbidden.html", message=message, error_code=403), 403
        return jsonify({"error": message}), 403

    venue = services.get_venue(db, venue_id)
    if venue is None:
        if is_html:
            return render_template("events/not_found.html"), 404
        return jsonify({"error": "Salon bulunamadı."}), 404

    if request.method == "POST":
        data = request.get_json(silent=True) if request.is_json else request.form
        ok, updated, errors = services.update_venue(
            db,
            venue_id,
            data.get("name"),
            data.get("address"),
            data.get("capacity"),
        )
        if ok:
            msg = "Salon bilgileri başarıyla güncellendi."
            if is_html:
                flash(msg, "success")
                return redirect(url_for("events.venues_list_ui"))
            return jsonify({"message": msg, "venue": updated}), 200

        if is_html:
            for err in errors:
                flash(err, "error")
            return redirect(url_for("events.edit_venue_ui", venue_id=venue_id))

        status = 409 if errors == ["Bu isimde bir salon zaten mevcut."] else 400
        return jsonify({"error": errors[0], "errors": errors}), status

    return render_template("events/edit_venue.html", venue=venue)


@bp.route("/venues/<int:venue_id>/delete", methods=["POST"], strict_slashes=False)
@role_required("admin")
def delete_venue_ui(venue_id):
    """Bağlı etkinliği olmayan salonu siler (BR-2.1). Yalnızca güncel admin."""
    db = get_db()
    is_html = _wants_html()

    if not _is_current_admin(db, g.user_id, session.get("user_role")):
        message = "Salon silmek için güncel yönetici yetkisine sahip olmalısınız."
        if is_html:
            flash(message, "error")
            return redirect(url_for("events.venues_list_ui"))
        return jsonify({"error": message}), 403

    ok, errors = services.delete_venue(db, venue_id)
    if ok:
        msg = "Salon başarıyla silindi."
        if is_html:
            flash(msg, "success")
            return redirect(url_for("events.venues_list_ui"))
        return jsonify({"message": msg}), 200

    message = errors[0]
    if is_html:
        flash(message, "error")
        return redirect(url_for("events.venues_list_ui"))

    if message == "Salon bulunamadı.":
        status = 404
    elif "bağlı" in message.lower():
        status = 409
    else:
        status = 400
    return jsonify({"error": message, "errors": errors}), status
