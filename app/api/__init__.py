"""Mobile & REST API blueprint (/api).

İş kurallarını tekrarlamadan doğrudan Accounts ve Events servislerine delege eder (BR-5).
"""

from flask import Blueprint, jsonify, request, session

from app.accounts import services as accounts_services
from app.core.db import get_db
from app.events import services as events_services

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
