"""Koltuk kilitleme ve Ã¶deme iÅŸ kurallarÄ± (SQLite Ã¼zerinden)."""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from app.core.db import get_db
from app.payments.gateway import get_payment_gateway

# Koltuk kilidi sÃ¼resi (dakika)
LOCK_MINUTES = 10

# GeÃ§erli kart numarasÄ± uzunluÄŸu (BR-4.3)
CARD_LENGTH = 16

# Ä°stekte etkinlik numarasÄ± gelmezse kullanÄ±lÄ±r
DEFAULT_EVENT_ID = 1

# Eski kabul kriteri: log dosyasÄ± da oluÅŸmaya devam eder
LOG_FILE = Path(__file__).resolve().parents[2] / "payment_logs.json"


def _iso(moment):
    """Tarihleri ISO metin olarak saklarÄ±z; metin olarak da doÄŸru sÄ±ralanÄ±r."""
    return moment.isoformat(timespec="seconds")


def _release_expired(db, now):
    """SÃ¼resi dolan kilitleri serbest bÄ±rakÄ±r."""
    db.execute(
        "UPDATE seats SET status = 'available', locked_until = NULL, locked_by = NULL "
        "WHERE status = 'locked' AND locked_until <= ?",
        (_iso(now),),
    )


def lock_seats(seats, event_id=DEFAULT_EVENT_ID, now=None, user_id=None):
    """KoltuklarÄ± 10 dk kilitler.

    BaÅŸarÄ±lÄ±ysa (True, None, bitiÅŸ_zamanÄ±), Ã§akÄ±ÅŸma varsa
    (False, Ã§akÄ±ÅŸan_koltuklar, None) dÃ¶ner.
    """
    now = now or datetime.now()
    expires = now + timedelta(minutes=LOCK_MINUTES)
    db = get_db()

    # BEGIN IMMEDIATE: yazma kilidini hemen alÄ±r, eÅŸ zamanlÄ± yarÄ±ÅŸ durumunda
    # kilit alÄ±nÄ±ncaya kadar kÄ±sa sÃ¼reli tekrar dener.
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
            # Koltuk kaydÄ± yoksa oluÅŸtur, varsa dokunma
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
            # Bir koltuk bile doluysa hiÃ§birini kilitleme: iÅŸlemi geri al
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
        # VeritabanÄ± hatasÄ±nda yarÄ±m iÅŸlem kalmasÄ±n, hata yukarÄ± iletilir
        db.rollback()
        raise


def unlock_seats(seats, event_id=DEFAULT_EVENT_ID, now=None):
    """Kilitli koltuklarÄ± manuel olarak serbest bÄ±rakÄ±r.

    YalnÄ±zca 'locked' durumdaki koltuklar serbest bÄ±rakÄ±lÄ±r;
    'sold' veya 'available' koltuklar deÄŸiÅŸtirilmez.

    BaÅŸarÄ±lÄ±ysa (True, serbest_bÄ±rakÄ±lan_koltuklar) dÃ¶ner.
    HiÃ§ 'locked' koltuk bulunamazsa (False, []) dÃ¶ner.
    """
    now = now or datetime.now()
    db = get_db()

    db.execute("BEGIN IMMEDIATE")
    try:
        # Ã–nce sÃ¼resi dolan kilitleri serbest bÄ±rak
        _release_expired(db, now)

        released = []
        for code in seats:
            row = db.execute(
                "SELECT status FROM seats WHERE event_id = ? AND seat_code = ?",
                (event_id, code),
            ).fetchone()
            # YalnÄ±zca 'locked' olan koltuklar serbest bÄ±rakÄ±lÄ±r
            if row is not None and row["status"] == "locked":
                db.execute(
                    "UPDATE seats SET status = 'available', locked_until = NULL, locked_by = NULL "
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
    """KoltuklarÄ±n gÃ¼ncel durumlarÄ±nÄ± dÃ¶ner.

    SÃ¼resi dolan kilitler varsa sorgulamadan Ã¶nce serbest bÄ±rakÄ±lÄ±r.
    `seats` None ise ilgili etkinliÄŸe ait kayÄ±tlÄ± tÃ¼m koltuklar dÃ¶ner.
    `seats` liste ise listedeki her koltuk (kayÄ±t yoksa 'available' olarak eklenerek) dÃ¶ner.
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



def _decide_payment(db, card_number, seats, event_id, amount):
    """KoltuklarÄ± doÄŸrular, ardÄ±ndan sunucuda hesaplanan tutarÄ± tahsil eder."""
    if not seats:
        return False, "En az bir koltuk seÃ§ilmelidir"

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

    if sold:
        return False, "Koltuk zaten satÄ±lmÄ±ÅŸ"
    if not_locked:
        return False, "Koltuk kilitli deÄŸil"

    gateway = get_payment_gateway()
    charge_result = gateway.charge(card_number, amount=amount)

    if not charge_result["success"]:
        return False, charge_result["message"]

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
    """Kart numarasÄ±ndaki boÅŸluk ve tire karakterlerini temizler."""
    if not isinstance(raw_card, str):
        return ""
    return raw_card.replace(" ", "").replace("-", "").strip()


def check_rate_limit(client_id: str, now=None) -> bool:
    """Belirli bir istemci iÃ§in art arda hatalÄ± deneme sayÄ±sÄ±nÄ± denetler."""
    try:
        from flask import current_app

        if current_app and current_app.config.get("TESTING") and not current_app.config.get("ENABLE_RATE_LIMIT"):
            return True
    except RuntimeError:
        pass

    now = now or datetime.now()
    cutoff = now - timedelta(seconds=FAILED_WINDOW_SECONDS)
    attempts = [t for t in _FAILED_ATTEMPTS.get(client_id, []) if t > cutoff]
    _FAILED_ATTEMPTS[client_id] = attempts
    return len(attempts) < MAX_FAILED_ATTEMPTS


def record_failed_attempt(client_id: str, now=None):
    """HatalÄ± denemeyi hafÄ±zaya ekler."""
    try:
        from flask import current_app

        if current_app and current_app.config.get("TESTING") and not current_app.config.get("ENABLE_RATE_LIMIT"):
            return
    except RuntimeError:
        pass

    now = now or datetime.now()
    _FAILED_ATTEMPTS.setdefault(client_id, []).append(now)


def reset_rate_limit(client_id: str):
    """BaÅŸarÄ±lÄ± iÅŸlemde limit sayacÄ±nÄ± sÄ±fÄ±rlar."""
    _FAILED_ATTEMPTS.pop(client_id, None)


def clear_failed_attempts():
    """TÃ¼m baÅŸarÄ±sÄ±z deneme kayÄ±tlarÄ±nÄ± temizler."""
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
    """Sahte Ã¶deme. Her deneme (baÅŸarÄ±lÄ±/baÅŸarÄ±sÄ±z) payments tablosuna yazÄ±lÄ±r.

    BaÅŸarÄ±lÄ± Ã¶demede tek bir transaction iÃ§inde reservation ve reservation_seats
    kayÄ±tlarÄ± ve bilet bilgisi oluÅŸturulur.
    idempotency_key verilmiÅŸse ve daha Ã¶nce kaydedilmiÅŸse mevcut rezervasyon dÃ¶ner.
    """
    now = now or datetime.now()
    card_number = sanitize_card_number(card_number)

    if not check_rate_limit(client_id, now):
        return {
            "success": False,
            "message": "Ã‡ok fazla baÅŸarÄ±sÄ±z deneme, lÃ¼tfen daha sonra tekrar deneyin.",
        }

    db = get_db()

    db.execute("BEGIN IMMEDIATE")
    try:
        # Idempotency kontrolÃ¼: aynÄ± anahtar varsa tekrar Ã§ekim yapma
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
            "SELECT price FROM events WHERE id = ?",
            (event_id,),
        ).fetchone()

        if event is None:
            raise ValueError("Etkinlik bulunamadÄ±")

        if not seats or len(seats) != len(set(seats)):
            raise ValueError("Koltuk seÃ§imi geÃ§ersiz")

        server_amount = float(event["price"]) * len(seats)

        success, message = _decide_payment(
            db, card_number, seats, event_id, server_amount
        )

        # KartÄ±n tamamÄ±nÄ± saklamayÄ±z; yalnÄ±zca son 4 hane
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
    """payments tablosunu payment_logs.json dosyasÄ±na yazar (eski kabul kriteri)."""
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
    LOG_FILE.write_text(
        json.dumps(logs, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def get_user_tickets(user_id: int):
    """KullanÄ±cÄ±nÄ±n satÄ±n aldÄ±ÄŸÄ± ve rezerve ettiÄŸi tÃ¼m biletleri dÃ¶ner."""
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
        tickets.append({
            "reservation_id": row["reservation_id"],
            "ticket_code": row["ticket_code"],
            "status": row["status"],
            "created_at": row["created_at"],
            "amount": row["amount"],
            "event_id": row["event_id"],
            "seats": seats_data,
        })
    return tickets