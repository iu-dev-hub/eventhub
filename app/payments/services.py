"""Koltuk kilitleme ve ödeme iş kuralları (SQLite üzerinden)."""

import json
import math
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

from app.core.db import get_db
from app.payments.gateway import get_payment_gateway

# Koltuk kilidi süresi (dakika) — BR-3.5 (Tickets ile hizalı: 15 dk)
LOCK_MINUTES = 15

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
    """Süresi dolan kilitleri serbest bırakır ve kilit sahibini temizler."""
    db.execute(
        "UPDATE seats SET status = 'available', locked_until = NULL, locked_by = NULL "
        "WHERE status = 'locked' AND locked_until <= ?",
        (_iso(now),),
    )


def _begin_immediate_with_retry(db):
    """Yazma kilidini alır; eş zamanlı yarışta kısa süreli tekrar dener."""
    for attempt in range(5):
        try:
            db.execute("BEGIN IMMEDIATE")
            return
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < 4:
                time.sleep(0.02 * (attempt + 1))
                continue
            raise


def lock_seats(seats, event_id=DEFAULT_EVENT_ID, now=None, user_id=None):
    """Koltukları 10 dk kilitler ve kilitleyen kullanıcıyı kaydeder.

    Başarılıysa (True, None, bitiş_zamanı), çakışma varsa
    (False, çakışan_koltuklar, None) döner.
    """
    now = now or datetime.now()
    expires = now + timedelta(minutes=LOCK_MINUTES)
    db = get_db()

    _begin_immediate_with_retry(db)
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
                "UPDATE seats SET status = 'locked', locked_until = ?, locked_by = ? "
                "WHERE event_id = ? AND seat_code = ?",
                (_iso(expires), user_id, event_id, code),
            )
        db.commit()
        return True, None, expires
    except sqlite3.Error:
        # Veritabanı hatasında yarım işlem kalmasın, hata yukarı iletilir
        db.rollback()
        raise


def unlock_seats_with_status(seats, event_id=DEFAULT_EVENT_ID, now=None, user_id=None):
    """Kilitli koltukları sahiplik kontrolü yaparak serbest bırakır.

    Yalnızca 'locked' durumdaki ve kilidi açmaya yetkili kullanıcıya ait
    koltuklar serbest bırakılır; 'sold' veya 'available' koltuklar değiştirilmez.

    Dönüş: (ok, released, error_reason)
    - error_reason: None (başarılı), "forbidden" (başka kullanıcı kilitlemiş),
      "not_locked" (serbest bırakılacak kilitli koltuk yok).
    """
    if not seats:
        return False, [], "not_locked"

    now = now or datetime.now()
    db = get_db()

    _begin_immediate_with_retry(db)
    try:
        # Önce süresi dolan kilitleri serbest bırak
        _release_expired(db, now)

        released = []
        forbidden = False
        for code in seats:
            row = db.execute(
                "SELECT status, locked_by FROM seats WHERE event_id = ? AND seat_code = ?",
                (event_id, code),
            ).fetchone()
            if row is None or row["status"] != "locked":
                continue

            owner = row["locked_by"]
            # Sahibi kayıtlı bir kilit yalnızca o kullanıcı tarafından açılabilir
            if owner is not None and (user_id is None or str(owner) != str(user_id)):
                forbidden = True
                continue
            # Sahipsiz eski kayıtlarda kimlik belirtilmişse başka kullanıcının açmasını engelle
            if owner is None and user_id is not None:
                forbidden = True
                continue

            db.execute(
                "UPDATE seats SET status = 'available', locked_until = NULL, locked_by = NULL "
                "WHERE event_id = ? AND seat_code = ?",
                (event_id, code),
            )
            released.append(code)

        db.commit()
        if released:
            return True, released, None
        if forbidden:
            return False, [], "forbidden"
        return False, [], "not_locked"
    except sqlite3.Error:
        db.rollback()
        raise


def unlock_seats(seats, event_id=DEFAULT_EVENT_ID, now=None, user_id=None):
    """Kilitli koltukları manuel olarak serbest bırakır.

    Başarılıysa (True, serbest_bırakılan_koltuklar) döner.
    Serbest bırakılacak uygun koltuk yoksa (False, []) döner.
    """
    ok, released, _ = unlock_seats_with_status(seats, event_id=event_id, now=now, user_id=user_id)
    return ok, released
def get_seats_status(seats=None, event_id=DEFAULT_EVENT_ID, now=None):
    """Koltukların güncel durumlarını döner.

    Süresi dolan kilitler varsa sorgulamadan önce serbest bırakılır.
    `seats` None ise ilgili etkinliğe ait kayıtlı tüm koltuklar döner.
    `seats` liste ise listedeki her koltuk (kayıt yoksa 'available' olarak eklenerek) döner.
    """
    now = now or datetime.now()
    db = get_db()

    _begin_immediate_with_retry(db)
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


def _validate_client_amount(amount):
    """İstemciden gelen tutar verilmişse pozitif sayı olup olmadığını denetler."""
    if amount is None:
        return True
    if isinstance(amount, bool):
        return False
    try:
        numeric = float(amount)
    except (TypeError, ValueError):
        return False
    return math.isfinite(numeric) and numeric > 0


def _decide_payment(db, card_number, seats, event_id, amount, user_id=None, now=None):
    """Koltuk kilidini, sahibini ve süresini doğrulayarak ödeme yapar."""
    if not seats:
        return False, "En az bir koltuk seçilmelidir"

    if (
        amount is None
        or isinstance(amount, bool)
        or not math.isfinite(float(amount))
        or amount <= 0
    ):
        return False, "Geçersiz ödeme tutarı"

    now_iso = _iso(now or datetime.now())

    for code in seats:
        row = db.execute(
            "SELECT status, locked_until, locked_by FROM seats "
            "WHERE event_id = ? AND seat_code = ?",
            (event_id, code),
        ).fetchone()

        if row is not None and row["status"] == "sold":
            return False, "Koltuk zaten satılmış"

        if row is None or row["status"] != "locked":
            return False, "Koltuk kilitli değil"

        if not row["locked_until"] or row["locked_until"] <= now_iso:
            return False, "Koltuk kilidinin süresi dolmuş"

        if user_id is None:
            return False, "Ödeme için kullanıcı girişi gerekli"

        if row["locked_by"] is None or str(row["locked_by"]) != str(user_id):
            return False, "Bu koltuk başka bir kullanıcı tarafından kilitlenmiş"
    gateway = get_payment_gateway()
    charge_result = gateway.charge(card_number, amount=amount)

    if not charge_result["success"]:
        return False, charge_result["message"]

    for code in seats:
        db.execute(
            "UPDATE seats SET status = 'sold', locked_until = NULL, locked_by = NULL "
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


def _rate_limit_disabled() -> bool:
    """Test ortamında rate limit özellikle açılmadıysa devre dışı bırakır."""
    try:
        from flask import current_app

        return bool(
            current_app
            and current_app.config.get("TESTING")
            and not current_app.config.get("ENABLE_RATE_LIMIT")
        )
    except RuntimeError:
        return False


def check_rate_limit(client_id: str, now=None) -> bool:
    """Belirli bir istemci için art arda hatalı deneme sayısını denetler."""
    if _rate_limit_disabled():
        return True

    now = now or datetime.now()
    cutoff = now - timedelta(seconds=FAILED_WINDOW_SECONDS)
    attempts = [t for t in _FAILED_ATTEMPTS.get(client_id, []) if t > cutoff]
    _FAILED_ATTEMPTS[client_id] = attempts
    return len(attempts) < MAX_FAILED_ATTEMPTS


def record_failed_attempt(client_id: str, now=None):
    """Hatalı denemeyi hafızaya ekler."""
    if _rate_limit_disabled():
        return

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
    """Ödeme işlemi. Her deneme (başarılı/başarısız) payments tablosuna yazılır.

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

    if not isinstance(seats, list) or not seats or len(seats) != len(set(seats)):
        return {"success": False, "message": "Koltuk seçimi geçersiz"}

    if not _validate_client_amount(amount):
        return {"success": False, "message": "Geçersiz ödeme tutarı"}

    db = get_db()

    _begin_immediate_with_retry(db)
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

        event = db.execute(
            "SELECT price, start_time FROM events WHERE id = ?",
            (event_id,),
        ).fetchone()

        if event is None:
            db.rollback()
            return {"success": False, "message": "Etkinlik bulunamadı"}

        is_student = False
        if user_id is not None:
            user_row = db.execute(
                "SELECT is_student FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            is_student = bool(user_row and user_row["is_student"])

        unit_price = calculate_discounted_unit_price(
            float(event["price"]),
            event["start_time"] if "start_time" in event.keys() else None,
            is_student=is_student,
            now=now,
        )
        server_amount = round(unit_price * len(seats), 2)
        if float(event["price"]) > 0 and server_amount <= 0:
            db.rollback()
            return {"success": False, "message": "Geçersiz ödeme tutarı"}

        success, message = _decide_payment(
            db, card_number, seats, event_id, server_amount, user_id=user_id, now=now
        )

        # Kartın tamamını saklamayız; yalnızca son 4 hane
        last4 = card_number[-4:] if card_number.isdigit() else None
        cursor = db.execute(
            "INSERT INTO payments (amount, card_last4, success, message, seats, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (server_amount, last4, int(success), message, json.dumps(seats), _iso(now)),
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

            for idx, code in enumerate(seats, start=1):
                db.execute(
                    "INSERT INTO reservation_seats (reservation_id, event_id, "
                    "seat_code, created_at) VALUES (?, ?, ?, ?)",
                    (reservation_id, event_id, code, _iso(now)),
                )
                if user_id is not None:
                    qr_val = ticket_code if len(seats) == 1 else f"{ticket_code}-{idx}"
                    reserved_row = db.execute(
                        "SELECT id FROM tickets "
                        "WHERE event_id = ? AND user_id = ? AND status = 'reserved' "
                        "ORDER BY id LIMIT 1",
                        (event_id, user_id),
                    ).fetchone()
                    if reserved_row is not None:
                        db.execute(
                            "UPDATE tickets SET status = 'paid', qr_code = ? WHERE id = ?",
                            (qr_val, reserved_row["id"]),
                        )
                    else:
                        db.execute(
                            "INSERT INTO tickets (event_id, user_id, status, qr_code, created_at) "
                            "VALUES (?, ?, 'paid', ?, ?)",
                            (event_id, user_id, qr_val, _iso(now)),
                        )
        elif user_id is not None:
            # Ödeme başarısız olduğunda bekleyen bilet rezervasyonlarını iptal ederek kontenjanı aç
            db.execute(
                "UPDATE tickets SET status = 'cancelled' "
                "WHERE event_id = ? AND user_id = ? AND status = 'reserved'",
                (event_id, user_id),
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


def calculate_discounted_unit_price(
    base_price: float,
    start_time_str: str | None,
    *,
    is_student: bool = False,
    now: datetime | None = None,
) -> float:
    """BR-4.1 (14+ gün erken kayıt %20) ve BR-4.2 (öğrenci %25) indirimlerini hesaplar."""
    price = float(base_price)
    if price <= 0:
        return 0.0

    current_dt = now or datetime.now()
    if start_time_str:
        try:
            start_dt = datetime.fromisoformat(str(start_time_str).replace("Z", "+00:00"))
            if start_dt.tzinfo is not None and current_dt.tzinfo is None:
                start_dt = start_dt.replace(tzinfo=None)
            elif start_dt.tzinfo is None and current_dt.tzinfo is not None:
                current_dt = current_dt.replace(tzinfo=None)
            if start_dt - current_dt >= timedelta(days=14):
                price *= 0.80
        except ValueError:
            pass

    if is_student:
        price *= 0.75

    return round(price, 2)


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
