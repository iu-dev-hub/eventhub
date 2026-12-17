"""Koltuk kilitleme ve ödeme iş kuralları (SQLite üzerinden)."""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from app.core.db import get_db
from app.payments.gateway import get_payment_gateway

# Koltuk kilidi süresi (dakika)
LOCK_MINUTES = 10

# Geçerli kart numarası uzunluğu (BR-4.3)
CARD_LENGTH = 16

# İstekte etkinlik numarası gelmezse kullanılır
DEFAULT_EVENT_ID = 1

# Eski kabul kriteri: log dosyası da oluşmaya devam eder
LOG_FILE = Path(__file__).resolve().parents[2] / "payment_logs.json"


def _iso(moment):
    """Tarihleri ISO metin olarak saklarız; metin olarak da doğru sıralanır."""
    return moment.isoformat(timespec="seconds")


def _release_expired(db, now):
    """Süresi dolan kilitleri serbest bırakır."""
    db.execute(
        "UPDATE seats SET status = 'available', locked_until = NULL "
        "WHERE status = 'locked' AND locked_until <= ?",
        (_iso(now),),
    )


def lock_seats(seats, event_id=DEFAULT_EVENT_ID, now=None):
    """Koltukları 10 dk kilitler.

    Başarılıysa (True, None, bitiş_zamanı), çakışma varsa
    (False, çakışan_koltuklar, None) döner.
    """
    now = now or datetime.now()
    expires = now + timedelta(minutes=LOCK_MINUTES)
    db = get_db()

    # BEGIN IMMEDIATE: yazma kilidini hemen alır, eş zamanlı yarış durumunda
    # kilit alınıncaya kadar kısa süreli tekrar dener.
    import time

    for attempt in range(5):
        try:
            db.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 4:
                time.sleep(0.02 * (attempt + 1))
                continue
            raise
    try:
        _release_expired(db, now)

        taken = []
        for code in seats:
            # Koltuk kaydı yoksa oluştur, varsa dokunma
            db.execute(
                "INSERT OR IGNORE INTO seats (event_id, seat_code) VALUES (?, ?)",
                (event_id, code),
            )
            row = db.execute(
                "SELECT status FROM seats WHERE event_id = ? AND seat_code = ?",
                (event_id, code),
            ).fetchone()
            if row["status"] != "available":
                taken.append(code)

        if taken:
            # Bir koltuk bile doluysa hiçbirini kilitleme: işlemi geri al
            db.rollback()
            return False, taken, None

        for code in seats:
            db.execute(
                "UPDATE seats SET status = 'locked', locked_until = ? "
                "WHERE event_id = ? AND seat_code = ?",
                (_iso(expires), event_id, code),
            )
        db.commit()
        return True, None, expires
    except sqlite3.Error:
        # Veritabanı hatasında yarım işlem kalmasın, hata yukarı iletilir
        db.rollback()
        raise


def unlock_seats(seats, event_id=DEFAULT_EVENT_ID, now=None):
    """Kilitli koltukları manuel olarak serbest bırakır.

    Yalnızca 'locked' durumdaki koltuklar serbest bırakılır;
    'sold' veya 'available' koltuklar değiştirilmez.

    Başarılıysa (True, serbest_bırakılan_koltuklar) döner.
    Hiç 'locked' koltuk bulunamazsa (False, []) döner.
    """
    now = now or datetime.now()
    db = get_db()

    db.execute("BEGIN IMMEDIATE")
    try:
        # Önce süresi dolan kilitleri serbest bırak
        _release_expired(db, now)

        released = []
        for code in seats:
            row = db.execute(
                "SELECT status FROM seats WHERE event_id = ? AND seat_code = ?",
                (event_id, code),
            ).fetchone()
            # Yalnızca 'locked' olan koltuklar serbest bırakılır
            if row is not None and row["status"] == "locked":
                db.execute(
                    "UPDATE seats SET status = 'available', locked_until = NULL "
                    "WHERE event_id = ? AND seat_code = ?",
                    (event_id, code),
                )
                released.append(code)

        db.commit()
        if released:
            return True, released
        return False, []
    except sqlite3.Error:
        db.rollback()
        raise


def get_seats_status(seats=None, event_id=DEFAULT_EVENT_ID, now=None):
    """Koltukların güncel durumlarını döner.

    Süresi dolan kilitler varsa sorgulamadan önce serbest bırakılır.
    `seats` None ise ilgili etkinliğe ait kayıtlı tüm koltuklar döner.
    `seats` liste ise listedeki her koltuk (kayıt yoksa 'available' olarak eklenerek) döner.
    """
    now = now or datetime.now()
    db = get_db()

    db.execute("BEGIN IMMEDIATE")
    try:
        _release_expired(db, now)

        if seats is not None:
            for code in seats:
                db.execute(
                    "INSERT OR IGNORE INTO seats (event_id, seat_code) VALUES (?, ?)",
                    (event_id, code),
                )
            placeholders = ",".join("?" for _ in seats)
            rows = db.execute(
                f"SELECT seat_code, status, locked_until FROM seats "
                f"WHERE event_id = ? AND seat_code IN ({placeholders}) "
                f"ORDER BY seat_code",
                [event_id, *seats],
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT seat_code, status, locked_until FROM seats "
                "WHERE event_id = ? ORDER BY seat_code",
                (event_id,),
            ).fetchall()

        db.commit()
        return [
            {
                "seat_code": row["seat_code"],
                "status": row["status"],
                "locked_until": row["locked_until"],
            }
            for row in rows
        ]
    except sqlite3.Error:
        db.rollback()
        raise


def _decide_payment(db, card_number, seats, event_id):
    """Ödeme kurallarını uygular, (success, message) döner.

    Harici ödeme sağlayıcı gateway adaptörünü kullanarak işlemi onaylar ve
    başarılıysa koltukları "sold" yapar. Commit işini çağıran yapar.
    """
    gateway = get_payment_gateway()
    charge_result = gateway.charge(card_number, amount=100)
    if not charge_result["success"]:
        return False, charge_result["message"]

    sold = []
    not_locked = []
    for code in seats:
        row = db.execute(
            "SELECT status FROM seats WHERE event_id = ? AND seat_code = ?",
            (event_id, code),
        ).fetchone()
        if row is not None and row["status"] == "sold":
            sold.append(code)
        elif row is None or row["status"] != "locked":
            not_locked.append(code)

    # Satılmış koltuk ikinci kez satılamaz
    if sold:
        return False, "Koltuk zaten satılmış"
    # Ödemeden önce koltuk kilitli olmalı
    if not_locked:
        return False, "Koltuk kilitli değil"

    for code in seats:
        db.execute(
            "UPDATE seats SET status = 'sold', locked_until = NULL "
            "WHERE event_id = ? AND seat_code = ?",
            (event_id, code),
        )
    return True, charge_result["message"]


_FAILED_ATTEMPTS = {}
MAX_FAILED_ATTEMPTS = 5
FAILED_WINDOW_SECONDS = 300


def sanitize_card_number(raw_card: str) -> str:
    """Kart numarasındaki boşluk ve tire karakterlerini temizler."""
    if not isinstance(raw_card, str):
        return ""
    return raw_card.replace(" ", "").replace("-", "").strip()


def check_rate_limit(client_id: str, now=None) -> bool:
    """Belirli bir istemci için art arda hatalı deneme sayısını denetler."""
    try:
        from flask import current_app

        if (
            current_app
            and current_app.config.get("TESTING")
            and not current_app.config.get("ENABLE_RATE_LIMIT")
        ):
            return True
    except RuntimeError:
        pass

    now = now or datetime.now()
    cutoff = now - timedelta(seconds=FAILED_WINDOW_SECONDS)
    attempts = [t for t in _FAILED_ATTEMPTS.get(client_id, []) if t > cutoff]
    _FAILED_ATTEMPTS[client_id] = attempts
    return len(attempts) < MAX_FAILED_ATTEMPTS


def record_failed_attempt(client_id: str, now=None):
    """Hatalı denemeyi hafızaya ekler."""
    try:
        from flask import current_app

        if (
            current_app
            and current_app.config.get("TESTING")
            and not current_app.config.get("ENABLE_RATE_LIMIT")
        ):
            return
    except RuntimeError:
        pass

    now = now or datetime.now()
    _FAILED_ATTEMPTS.setdefault(client_id, []).append(now)


def reset_rate_limit(client_id: str):
    """Başarılı işlemde limit sayacını sıfırlar."""
    _FAILED_ATTEMPTS.pop(client_id, None)


def clear_failed_attempts():
    """Tüm başarısız deneme kayıtlarını temizler."""
    _FAILED_ATTEMPTS.clear()


def process_payment(
    card_number,
    amount,
    seats,
    event_id=DEFAULT_EVENT_ID,
    user_id=None,
    idempotency_key=None,
    client_id="default_client",
    now=None,
):
    """Sahte ödeme. Her deneme (başarılı/başarısız) payments tablosuna yazılır.

    Başarılı ödemede tek bir transaction içinde reservation ve reservation_seats
    kayıtları ve bilet bilgisi oluşturulur.
    idempotency_key verilmişse ve daha önce kaydedilmişse mevcut rezervasyon döner.
    """
    now = now or datetime.now()
    card_number = sanitize_card_number(card_number)

    if not check_rate_limit(client_id, now):
        return {
            "success": False,
            "message": "Çok fazla başarısız deneme, lütfen daha sonra tekrar deneyin.",
        }

    db = get_db()

    db.execute("BEGIN IMMEDIATE")
    try:
        # Idempotency kontrolü: aynı anahtar varsa tekrar çekim yapma
        if idempotency_key:
            existing = db.execute(
                "SELECT r.id, r.event_id, r.ticket_code, r.created_at, p.amount, p.seats "
                "FROM reservations r "
                "JOIN payments p ON r.payment_id = p.id "
                "WHERE r.idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing:
                db.rollback()
                return {
                    "success": True,
                    "ticketId": existing["ticket_code"],
                    "ticketCode": existing["ticket_code"],
                    "reservationId": existing["id"],
                    "eventId": existing["event_id"],
                    "seats": json.loads(existing["seats"]),
                    "createdAt": existing["created_at"],
                    "idempotent": True,
                }

        _release_expired(db, now)
        success, message = _decide_payment(db, card_number, seats, event_id)

        # Kartın tamamını saklamayız; yalnızca son 4 hane
        last4 = card_number[-4:] if card_number.isdigit() else None
        cursor = db.execute(
            "INSERT INTO payments (amount, card_last4, success, message, seats, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (amount, last4, int(success), message, json.dumps(seats), _iso(now)),
        )
        payment_id = cursor.lastrowid

        ticket_code = None
        reservation_id = None
        if success:
            ticket_code = f"T{payment_id:05d}"
            cursor_res = db.execute(
                "INSERT INTO reservations (payment_id, event_id, user_id, "
                "idempotency_key, ticket_code, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, 'confirmed', ?)",
                (
                    payment_id,
                    event_id,
                    user_id,
                    idempotency_key,
                    ticket_code,
                    _iso(now),
                ),
            )
            reservation_id = cursor_res.lastrowid

            for code in seats:
                db.execute(
                    "INSERT INTO reservation_seats (reservation_id, event_id, "
                    "seat_code, created_at) VALUES (?, ?, ?, ?)",
                    (reservation_id, event_id, code, _iso(now)),
                )

        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise

    _export_log(db)

    if success:
        reset_rate_limit(client_id)
        return {
            "success": True,
            "ticketId": ticket_code,
            "ticketCode": ticket_code,
            "reservationId": reservation_id,
            "eventId": event_id,
            "seats": seats,
            "createdAt": _iso(now),
        }
    record_failed_attempt(client_id, now)
    return {"success": False, "message": message}


def _export_log(db):
    """payments tablosunu payment_logs.json dosyasına yazar (eski kabul kriteri)."""
    rows = db.execute(
        "SELECT created_at, seats, success, message FROM payments ORDER BY id"
    ).fetchall()
    logs = [
        {
            "tarih": row["created_at"],
            "koltuklar": json.loads(row["seats"]),
            "success": bool(row["success"]),
            "mesaj": row["message"],
        }
        for row in rows
    ]
    LOG_FILE.write_text(json.dumps(logs, ensure_ascii=False, indent=2), encoding="utf-8")


def _format_event_datetime(value) -> str:
    """ISO tarih metnini arayüz için gg.aa.yyyy ss:dd biçimine çevirir."""
    if value is None or str(value).strip() == "":
        return "Belirtilmedi"
    try:
        return datetime.fromisoformat(str(value)).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return str(value)


def format_tl(amount: float) -> str:
    """Tutarı TL biçiminde metne çevirir."""
    numeric = float(amount)
    if numeric.is_integer():
        return f"{int(numeric)} TL"
    return f"{numeric:.2f} TL"


def build_order_summary(
    seats,
    event_id=DEFAULT_EVENT_ID,
    event_title=None,
    event_datetime=None,
    seat_price=None,
):
    """Ödeme sayfası sipariş özeti için etkinlik ve tutar bilgilerini hazırlar."""
    clean_seats = [str(s).strip() for s in (seats or []) if str(s).strip()]
    resolved_event_id = (
        event_id
        if isinstance(event_id, int) and not isinstance(event_id, bool) and event_id > 0
        else DEFAULT_EVENT_ID
    )

    db = get_db()
    row = db.execute(
        "SELECT id, title, start_time, price FROM events WHERE id = ?",
        (resolved_event_id,),
    ).fetchone()

    default_price = 150.0
    if row is not None:
        db_title = row["title"] or "EventHub Etkinliği"
        db_datetime = _format_event_datetime(row["start_time"])
        db_price = (
            float(row["price"])
            if row["price"] is not None and float(row["price"]) > 0
            else default_price
        )
    else:
        db_title = "EventHub Etkinliği"
        db_datetime = "Belirtilmedi"
        db_price = default_price

    resolved_title = (
        str(event_title).strip()
        if event_title and str(event_title).strip()
        else db_title
    )
    resolved_datetime = (
        str(event_datetime).strip()
        if event_datetime and str(event_datetime).strip()
        else db_datetime
    )

    if seat_price is not None:
        try:
            parsed_price = float(seat_price)
            resolved_price = parsed_price if parsed_price > 0 else db_price
        except (TypeError, ValueError):
            resolved_price = db_price
    else:
        resolved_price = db_price

    total_amount = round(len(clean_seats) * resolved_price, 2)
    return {
        "event_id": resolved_event_id,
        "event_title": resolved_title,
        "event_datetime": resolved_datetime,
        "seats": clean_seats,
        "seat_price": resolved_price,
        "seat_price_display": format_tl(resolved_price),
        "total_amount": total_amount,
        "total_amount_display": format_tl(total_amount),
    }


def get_user_tickets(user_id: int):
    """Kullanıcının satın aldığı ve rezerve ettiği tüm biletleri döner."""
    db = get_db()
    rows = db.execute(
        "SELECT r.id AS reservation_id, r.ticket_code, r.status, r.created_at, "
        "r.event_id, p.amount, p.seats "
        "FROM reservations r "
        "LEFT JOIN payments p ON r.payment_id = p.id "
        "WHERE r.user_id = ? "
        "ORDER BY r.id DESC",
        (user_id,),
    ).fetchall()
    tickets = []
    for row in rows:
        seats_data = json.loads(row["seats"]) if row["seats"] else []
        tickets.append(
            {
                "reservation_id": row["reservation_id"],
                "ticket_code": row["ticket_code"],
                "status": row["status"],
                "created_at": row["created_at"],
                "amount": row["amount"],
                "event_id": row["event_id"],
                "seats": seats_data,
            }
        )
    return tickets


def get_reservation_order_summary(reservation_id: int, event_id: int | None = None):
    """#332: reservation_id ile sunucu tarafli siparis ozeti olusturur."""
    db = get_db()
    row = db.execute(
        """
        SELECT r.id AS reservation_id, r.event_id, r.user_id, r.ticket_code,
               r.status AS reservation_status,
               p.seats AS seats_json, p.amount AS payment_amount,
               e.title AS event_title, e.start_time AS event_start_time, e.price AS event_price
        FROM reservations r
        LEFT JOIN payments p ON r.payment_id = p.id
        LEFT JOIN events e ON r.event_id = e.id
        WHERE r.id = ?
        """,
        (reservation_id,),
    ).fetchone()
    if row is None:
        return None
    if event_id is not None and row["event_id"] != event_id:
        return None

    seats = json.loads(row["seats_json"]) if row["seats_json"] else []
    quantity = len(seats) if seats else 1
    unit_price = (
        float(row["event_price"])
        if row["event_price"] is not None and float(row["event_price"]) >= 0
        else float(row["payment_amount"] or 0.0)
    )
    total_amount = round(unit_price * quantity, 2)

    return {
        "reservation_id": row["reservation_id"],
        "ticket_code": row["ticket_code"],
        "reservation_status": row["reservation_status"],
        "event_id": row["event_id"],
        "event_title": row["event_title"] or "EventHub Etkinliği",
        "event_datetime": _format_event_datetime(row["event_start_time"]),
        "seats": seats,
        "quantity": quantity,
        "seat_price": unit_price,
        "seat_price_display": format_tl(unit_price),
        "total_amount": total_amount,
        "total_amount_display": format_tl(total_amount),
    }


def process_reservation_payment(
    card_number,
    reservation_id,
    user_id=None,
    idempotency_key=None,
    client_id="default_client",
    now=None,
):
    """#332: Koltuksuz rezervasyon tabanli odeme; tutar yalnizca sunucuda hesaplanir."""
    now = now or datetime.now()
    card_number = sanitize_card_number(card_number)

    if not check_rate_limit(client_id, now):
        return {
            "success": False,
            "message": "Çok fazla başarısız deneme, lütfen daha sonra tekrar deneyin.",
        }

    summary = get_reservation_order_summary(reservation_id)
    if summary is None:
        return {
            "success": False,
            "message": "Geçerli bir rezervasyon bulunamadı.",
        }

    server_amount = summary["total_amount"]
    event_id = summary["event_id"]
    seats = summary["seats"]

    gateway = get_payment_gateway()
    charge_result = gateway.charge(card_number, amount=server_amount)
    success = bool(charge_result.get("success"))
    message = charge_result.get("message", "Ödeme başarısız")

    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        last4 = card_number[-4:] if card_number.isdigit() else None
        cursor = db.execute(
            "INSERT INTO payments (amount, card_last4, success, message, seats, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (server_amount, last4, int(success), message, json.dumps(seats), _iso(now)),
        )
        payment_id = cursor.lastrowid
        ticket_code = summary["ticket_code"] or f"T{payment_id:05d}"

        if success:
            db.execute(
                "UPDATE reservations SET payment_id = ?, ticket_code = ?, status = 'confirmed' "
                "WHERE id = ?",
                (payment_id, ticket_code, reservation_id),
            )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise

    _export_log(db)

    if success:
        reset_rate_limit(client_id)
        return {
            "success": True,
            "ticketId": ticket_code,
            "ticketCode": ticket_code,
            "reservationId": reservation_id,
            "eventId": event_id,
            "seats": seats,
            "quantity": summary["quantity"],
            "amount": server_amount,
            "createdAt": _iso(now),
        }
    record_failed_attempt(client_id, now)
    return {"success": False, "message": message}
