"""Bilet iptali ve organizatör etkinlik iptali iade süreci (BR-4.4, BR-4.5, #334)."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone

from app.core.db import get_db
from app.payments.gateway import get_payment_gateway

FULL_REFUND_HOURS = 168
HALF_REFUND_HOURS = 48
RETRYABLE_ERROR_CODES = frozenset(
    {"TEMPORARY_ERROR", "TIMEOUT", "SERVICE_UNAVAILABLE", "RATE_LIMITED"}
)


def _to_utc(dt: datetime | str) -> datetime:
    parsed = datetime.fromisoformat(dt.replace("Z", "+00:00")) if isinstance(dt, str) else dt
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _iso_utc(dt: datetime) -> str:
    return _to_utc(dt).isoformat(timespec="seconds")


def ensure_refunds_table(db) -> None:
    """İade kayıtları ve mükerrer işlem engeli tablosunu güvenle oluşturur."""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS refunds (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            reservation_id  INTEGER,
            ticket_id       INTEGER,
            payment_id      INTEGER,
            event_id        INTEGER NOT NULL,
            idempotency_key TEXT    NOT NULL UNIQUE,
            reason          TEXT    NOT NULL,
            refund_rate     REAL    NOT NULL CHECK (refund_rate IN (0.0, 0.5, 1.0)),
            original_amount REAL    NOT NULL DEFAULT 0,
            refund_amount   REAL    NOT NULL DEFAULT 0,
            status          TEXT    NOT NULL
                            CHECK (status IN ('pending', 'refunded', 'no_refund', 'failed')),
            refund_ref      TEXT,
            attempts        INTEGER NOT NULL DEFAULT 0,
            last_error      TEXT,
            created_at      TEXT    NOT NULL,
            updated_at      TEXT    NOT NULL
        )
        """
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_refunds_event_id ON refunds (event_id)")


def calculate_refund_rate(
    event_start_time: datetime | str,
    cancelled_at: datetime | str | None = None,
) -> float:
    """BR-4.4: >=7 gün (168sa) %100, 2-6 gün (48-167sa) %50, <48sa %0."""
    start_dt = _to_utc(event_start_time)
    cancel_dt = _to_utc(cancelled_at or datetime.now(timezone.utc))
    hours_left = (start_dt - cancel_dt).total_seconds() / 3600.0
    if hours_left >= FULL_REFUND_HOURS:
        return 1.0
    if hours_left >= HALF_REFUND_HOURS:
        return 0.5
    return 0.0


def execute_gateway_refund_with_retry(
    gateway,
    transaction_id: str,
    amount: float,
    currency: str = "TRY",
    idempotency_key: str | None = None,
    max_retries: int = 3,
    backoff_seconds: float = 0.05,
    sleep_fn=time.sleep,
) -> tuple[dict, int]:
    """Geçici hatalarda exponential backoff ile güvenli iade denemesi yapar."""
    attempts = 0
    last_result = {
        "success": False,
        "retryable": False,
        "error_code": "UNKNOWN",
        "message": "İade işlemi gerçekleştirilemedi.",
        "refund_id": None,
    }
    for attempt in range(max(1, max_retries)):
        attempts += 1
        try:
            result = gateway.refund(
                transaction_id=transaction_id,
                amount=amount,
                currency=currency,
                idempotency_key=idempotency_key,
            )
        except (TimeoutError, ConnectionError, OSError) as exc:
            last_result = {
                "success": False,
                "retryable": True,
                "error_code": "TEMPORARY_ERROR",
                "message": str(exc) or "Geçici ödeme sağlayıcı hatası",
                "refund_id": None,
            }
        else:
            if result.get("success"):
                return result, attempts
            last_result = result
            is_retryable = bool(result.get("retryable")) or (
                result.get("error_code") in RETRYABLE_ERROR_CODES
            )
            if not is_retryable:
                return result, attempts
        if attempt < max_retries - 1 and backoff_seconds > 0:
            sleep_fn(backoff_seconds * (2**attempt))
    return last_result, attempts


def _existing_refund_response(row) -> dict:
    return {
        "success": row["status"] in ("refunded", "no_refund"),
        "idempotent": True,
        "status": row["status"],
        "refundRate": row["refund_rate"],
        "originalAmount": row["original_amount"],
        "refundAmount": row["refund_amount"],
        "refundRef": row["refund_ref"],
        "attempts": row["attempts"],
        "eventId": row["event_id"],
        "reservationId": row["reservation_id"],
        "ticketId": row["ticket_id"],
        "paymentId": row["payment_id"],
        "message": (
            "Bu işlem için iade zaten tamamlanmış."
            if row["status"] in ("refunded", "no_refund")
            else row["last_error"] or "İade işlemi beklemede."
        ),
    }


def _release_reservation_seats(db, reservation_id: int, event_id: int, seats_json: str | None):
    db.execute("DELETE FROM reservation_seats WHERE reservation_id = ?", (reservation_id,))
    for code in json.loads(seats_json) if seats_json else []:
        db.execute(
            "UPDATE seats SET status = 'available', locked_until = NULL "
            "WHERE event_id = ? AND seat_code = ?",
            (event_id, code),
        )


def refund_reservation(
    reservation_id: int,
    user_id: int | None = None,
    idempotency_key: str | None = None,
    reason: str = "participant_cancellation",
    now: datetime | str | None = None,
    max_retries: int = 3,
    backoff_seconds: float = 0.05,
    sleep_fn=time.sleep,
) -> dict:
    """Rezervasyon/ödeme bazlı iade işlemi (BR-4.4 ve BR-4.5)."""
    now_dt = _to_utc(now or datetime.now(timezone.utc))
    now_iso = _iso_utc(now_dt)
    idem_key = idempotency_key or f"refund:reservation:{reservation_id}"
    db = get_db()
    ensure_refunds_table(db)

    existing = db.execute(
        "SELECT * FROM refunds WHERE idempotency_key = ? OR reservation_id = ? "
        "ORDER BY id DESC LIMIT 1",
        (idem_key, reservation_id),
    ).fetchone()
    if existing and existing["status"] in ("refunded", "no_refund"):
        return _existing_refund_response(existing)

    row = db.execute(
        """
        SELECT r.id AS reservation_id, r.payment_id, r.event_id, r.user_id,
               r.ticket_code, r.status AS reservation_status,
               p.amount AS payment_amount, p.success AS payment_success,
               p.seats AS seats_json,
               e.start_time AS event_start_time, e.status AS event_status
        FROM reservations r
        JOIN payments p ON r.payment_id = p.id
        LEFT JOIN events e ON r.event_id = e.id
        WHERE r.id = ?
        """,
        (reservation_id,),
    ).fetchone()
    if row is None:
        return {"success": False, "status": "not_found", "message": "Rezervasyon bulunamadı."}
    if user_id is not None and row["user_id"] is not None and row["user_id"] != user_id:
        return {
            "success": False,
            "status": "forbidden",
            "message": "Bu rezervasyonu iptal etme yetkiniz yok.",
        }
    if not row["payment_success"]:
        return {
            "success": False,
            "status": "invalid",
            "message": "Ödenmemiş kayıt için iade yapılamaz.",
        }

    if reason == "event_cancelled" or row["event_status"] == "cancelled":
        effective_reason = "event_cancelled"
        refund_rate = 1.0
    else:
        effective_reason = reason
        if not row["event_start_time"]:
            return {
                "success": False,
                "status": "invalid",
                "message": "Etkinlik başlangıç zamanı bulunamadı.",
            }
        refund_rate = calculate_refund_rate(row["event_start_time"], now_dt)

    original_amount = float(row["payment_amount"] or 0.0)
    refund_amount = round(original_amount * refund_rate, 2)

    if refund_amount <= 0.0:
        ok, final_status, refund_ref, attempts, last_error = True, "no_refund", None, 0, None
        message = "Etkinliğe 48 saatten az kaldığı için %0 iade uygulandı; bilet iptal edildi."
    else:
        txn_ref = row["ticket_code"] or f"PAY-{row['payment_id']}"
        gw_result, attempts = execute_gateway_refund_with_retry(
            gateway=get_payment_gateway(),
            transaction_id=txn_ref,
            amount=refund_amount,
            idempotency_key=idem_key,
            max_retries=max_retries,
            backoff_seconds=backoff_seconds,
            sleep_fn=sleep_fn,
        )
        ok = bool(gw_result.get("success"))
        final_status = "refunded" if ok else "failed"
        refund_ref = gw_result.get("refund_id") if ok else None
        last_error = None if ok else gw_result.get("message", "İade başarısız")
        message = gw_result.get("message", "İade tamamlandı." if ok else "İade başarısız.")

    db.execute("BEGIN IMMEDIATE")
    try:
        prev = db.execute(
            "SELECT * FROM refunds WHERE idempotency_key = ? OR reservation_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (idem_key, reservation_id),
        ).fetchone()
        if prev and prev["status"] in ("refunded", "no_refund"):
            db.rollback()
            return _existing_refund_response(prev)

        total_attempts = (prev["attempts"] if prev else 0) + attempts
        if prev:
            db.execute(
                """
                UPDATE refunds
                SET reason = ?, refund_rate = ?, original_amount = ?, refund_amount = ?,
                    status = ?, refund_ref = ?, attempts = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    effective_reason, refund_rate, original_amount, refund_amount,
                    final_status, refund_ref, total_attempts, last_error, now_iso, prev["id"],
                ),
            )
        else:
            db.execute(
                """
                INSERT INTO refunds (
                    reservation_id, ticket_id, payment_id, event_id, idempotency_key,
                    reason, refund_rate, original_amount, refund_amount, status,
                    refund_ref, attempts, last_error, created_at, updated_at
                ) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reservation_id, row["payment_id"], row["event_id"], idem_key,
                    effective_reason, refund_rate, original_amount, refund_amount,
                    final_status, refund_ref, total_attempts, last_error, now_iso, now_iso,
                ),
            )
        if ok:
            db.execute(
                "UPDATE reservations SET status = 'cancelled' WHERE id = ?",
                (reservation_id,),
            )
            _release_reservation_seats(db, reservation_id, row["event_id"], row["seats_json"])
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise

    return {
        "success": ok,
        "idempotent": False,
        "status": final_status,
        "refundRate": refund_rate,
        "originalAmount": original_amount,
        "refundAmount": refund_amount,
        "refundRef": refund_ref,
        "attempts": total_attempts,
        "eventId": row["event_id"],
        "reservationId": reservation_id,
        "paymentId": row["payment_id"],
        "message": message,
    }


def refund_ticket(
    ticket_id: int,
    amount: float | None = None,
    user_id: int | None = None,
    idempotency_key: str | None = None,
    reason: str = "participant_cancellation",
    now: datetime | str | None = None,
    max_retries: int = 3,
    backoff_seconds: float = 0.05,
    sleep_fn=time.sleep,
) -> dict:
    """tickets tablosundaki ödenmiş bir bilet için iade işlemi (BR-4.4, BR-4.5)."""
    now_dt = _to_utc(now or datetime.now(timezone.utc))
    now_iso = _iso_utc(now_dt)
    idem_key = idempotency_key or f"refund:ticket:{ticket_id}"
    db = get_db()
    ensure_refunds_table(db)

    existing = db.execute(
        "SELECT * FROM refunds WHERE idempotency_key = ? OR ticket_id = ? "
        "ORDER BY id DESC LIMIT 1",
        (idem_key, ticket_id),
    ).fetchone()
    if existing and existing["status"] in ("refunded", "no_refund"):
        return _existing_refund_response(existing)

    row = db.execute(
        """
        SELECT t.id AS ticket_id, t.event_id, t.user_id, t.status AS ticket_status,
               t.qr_code, e.start_time AS event_start_time, e.price AS event_price,
               e.status AS event_status
        FROM tickets t
        LEFT JOIN events e ON t.event_id = e.id
        WHERE t.id = ?
        """,
        (ticket_id,),
    ).fetchone()
    if row is None:
        return {"success": False, "status": "not_found", "message": "Bilet bulunamadı."}
    if user_id is not None and row["user_id"] != user_id:
        return {
            "success": False,
            "status": "forbidden",
            "message": "Bu bileti iptal etme yetkiniz yok.",
        }
    if row["ticket_status"] != "paid":
        return {
            "success": False,
            "status": "invalid",
            "message": "Yalnızca ödenmiş biletler için iade işlemi başlatılabilir.",
        }

    if reason == "event_cancelled" or row["event_status"] == "cancelled":
        effective_reason = "event_cancelled"
        refund_rate = 1.0
    else:
        effective_reason = reason
        if not row["event_start_time"]:
            return {
                "success": False,
                "status": "invalid",
                "message": "Etkinlik başlangıç zamanı bulunamadı.",
            }
        refund_rate = calculate_refund_rate(row["event_start_time"], now_dt)

    original_amount = float(amount if amount is not None else (row["event_price"] or 0.0))
    refund_amount = round(original_amount * refund_rate, 2)

    if refund_amount <= 0.0:
        ok, final_status, refund_ref, attempts, last_error = True, "no_refund", None, 0, None
        message = "Ücretsiz bilet veya 48 saatten az süre kaldığı için %0 iade uygulandı."
    else:
        txn_ref = row["qr_code"] or f"TICKET-{ticket_id}"
        gw_result, attempts = execute_gateway_refund_with_retry(
            gateway=get_payment_gateway(),
            transaction_id=txn_ref,
            amount=refund_amount,
            idempotency_key=idem_key,
            max_retries=max_retries,
            backoff_seconds=backoff_seconds,
            sleep_fn=sleep_fn,
        )
        ok = bool(gw_result.get("success"))
        final_status = "refunded" if ok else "failed"
        refund_ref = gw_result.get("refund_id") if ok else None
        last_error = None if ok else gw_result.get("message", "İade başarısız")
        message = gw_result.get("message", "İade tamamlandı." if ok else "İade başarısız.")

    db.execute("BEGIN IMMEDIATE")
    try:
        prev = db.execute(
            "SELECT * FROM refunds WHERE idempotency_key = ? OR ticket_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (idem_key, ticket_id),
        ).fetchone()
        if prev and prev["status"] in ("refunded", "no_refund"):
            db.rollback()
            return _existing_refund_response(prev)

        total_attempts = (prev["attempts"] if prev else 0) + attempts
        if prev:
            db.execute(
                """
                UPDATE refunds
                SET reason = ?, refund_rate = ?, original_amount = ?, refund_amount = ?,
                    status = ?, refund_ref = ?, attempts = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    effective_reason, refund_rate, original_amount, refund_amount,
                    final_status, refund_ref, total_attempts, last_error, now_iso, prev["id"],
                ),
            )
        else:
            db.execute(
                """
                INSERT INTO refunds (
                    reservation_id, ticket_id, payment_id, event_id, idempotency_key,
                    reason, refund_rate, original_amount, refund_amount, status,
                    refund_ref, attempts, last_error, created_at, updated_at
                ) VALUES (NULL, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id, row["event_id"], idem_key, effective_reason,
                    refund_rate, original_amount, refund_amount, final_status,
                    refund_ref, total_attempts, last_error, now_iso, now_iso,
                ),
            )
        if ok:
            db.execute("UPDATE tickets SET status = 'cancelled' WHERE id = ?", (ticket_id,))
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise

    return {
        "success": ok,
        "idempotent": False,
        "status": final_status,
        "refundRate": refund_rate,
        "originalAmount": original_amount,
        "refundAmount": refund_amount,
        "refundRef": refund_ref,
        "attempts": total_attempts,
        "eventId": row["event_id"],
        "ticketId": ticket_id,
        "message": message,
    }


def process_event_cancellation_refunds(
    event_id: int,
    now: datetime | str | None = None,
    max_retries: int = 3,
    backoff_seconds: float = 0.05,
    sleep_fn=time.sleep,
) -> dict:
    """BR-4.5: İptal edilen etkinliğin tüm ödenmiş bilet/rezervasyonlarına %100 iade uygular."""
    db = get_db()
    ensure_refunds_table(db)

    confirmed_reservations = db.execute(
        "SELECT id FROM reservations WHERE event_id = ? AND status = 'confirmed' ORDER BY id",
        (event_id,),
    ).fetchall()
    paid_tickets = db.execute(
        "SELECT id FROM tickets WHERE event_id = ? AND status = 'paid' ORDER BY id",
        (event_id,),
    ).fetchall()

    results = []
    refunded_count = 0
    failed_count = 0
    total_refunded = 0.0

    for res in confirmed_reservations:
        outcome = refund_reservation(
            reservation_id=res["id"],
            reason="event_cancelled",
            now=now,
            max_retries=max_retries,
            backoff_seconds=backoff_seconds,
            sleep_fn=sleep_fn,
        )
        results.append(outcome)
        if outcome["success"]:
            refunded_count += 1
            total_refunded += float(outcome.get("refundAmount") or 0.0)
        else:
            failed_count += 1

    for ticket in paid_tickets:
        outcome = refund_ticket(
            ticket_id=ticket["id"],
            reason="event_cancelled",
            now=now,
            max_retries=max_retries,
            backoff_seconds=backoff_seconds,
            sleep_fn=sleep_fn,
        )
        results.append(outcome)
        if outcome["success"]:
            refunded_count += 1
            total_refunded += float(outcome.get("refundAmount") or 0.0)
        else:
            failed_count += 1

    return {
        "eventId": event_id,
        "processed": len(results),
        "refundedCount": refunded_count,
        "failedCount": failed_count,
        "totalRefunded": round(total_refunded, 2),
        "results": results,
    }


def list_refunds(event_id: int | None = None, reservation_id: int | None = None) -> list[dict]:
    """Kayıtlı iade işlemlerini döner."""
    db = get_db()
    ensure_refunds_table(db)
    clauses = []
    params = []
    if event_id is not None:
        clauses.append("event_id = ?")
        params.append(event_id)
    if reservation_id is not None:
        clauses.append("reservation_id = ?")
        params.append(reservation_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.execute(f"SELECT * FROM refunds{where} ORDER BY id DESC", params).fetchall()
    return [dict(row) for row in rows]
