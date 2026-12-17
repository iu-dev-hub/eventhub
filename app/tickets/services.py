from datetime import datetime, timedelta, timezone

from app.core.db import get_db

# BR-3.3 — Satış etkinlikten 1 saat önce kapanır
SALES_CLOSE_MINUTES = 60

# İş kuralı sabitleri
ACTIVE_TICKET_STATUSES = (
    "reserved",
    "paid",
)  # Kontenjandan düşülen aktif/beklemedeki durumlar
CANCELLED_STATUS = "cancelled"
# Kullanıcı başına etkinlik bazlı bilet limiti (BR-3.1)
MAX_TICKETS_PER_USER_PER_EVENT = 2
# US #211 — Ücretli biletler için ödeme süresi (dakika)
PAYMENT_TIMEOUT_MINUTES = 15
# BR-3.4 — Teklif süresi, PO onayına kadar geçici değerdir.
WAITLIST_OFFER_DURATION_MINUTES = 15


def count_active_tickets(event_id: int) -> int:
    """Etkinlik için kontenjandan düşülen toplam bilet sayısını hesaplar (BR-3.2)."""
    row = (
        get_db()
        .execute(
            """
        SELECT COUNT(*) AS total
        FROM tickets
        WHERE event_id = ? AND status IN (?, ?)
        """,
            (event_id, *ACTIVE_TICKET_STATUSES),
        )
        .fetchone()
    )
    return row["total"]


def count_user_tickets_for_event(user_id: int, event_id: int) -> int:
    """Kullanıcının ilgili etkinlikteki aktif bilet sayısını döndürür (US #208)."""
    row = (
        get_db()
        .execute(
            """
        SELECT COUNT(*) AS total
        FROM tickets
        WHERE user_id = ? AND event_id = ? AND status IN (?, ?)
        """,
            (user_id, event_id, *ACTIVE_TICKET_STATUSES),
        )
        .fetchone()
    )
    return row["total"] if row else 0


def get_remaining_capacity(event_id: int) -> int:
    """Etkinliğin kalan kontenjanını hesaplar."""
    db = get_db()
    # Etkinlik özelindeki kapasiteyi sorgulama
    event_row = db.execute("SELECT capacity FROM events WHERE id = ?", (event_id,)).fetchone()

    if not event_row:
        raise ValueError("Etkinlik bulunamadı.")

    # Negatif kontenjan riskine karşı max(0, ...) koruması
    event_capacity = event_row["capacity"]
    active_tickets = count_active_tickets(event_id)

    remaining = event_capacity - active_tickets
    return max(0, remaining)


def count_pending_waitlist_offers(event_id: int) -> int:
    """BR-3.4: Sonuçlandırılmamış tekliflerin sayısını döndürür."""
    row = (
        get_db()
        .execute(
            """
        SELECT COUNT(*) AS total
        FROM waitlist_offers
        WHERE event_id = ?
          AND status = 'pending'
        """,
            (event_id,),
        )
        .fetchone()
    )

    return row["total"]


def get_available_capacity(event_id: int) -> int:
    """BR-3.4: Teklif hakları dışında satışa açık kontenjanı hesaplar."""
    remaining = get_remaining_capacity(event_id)
    pending_offers = count_pending_waitlist_offers(event_id)

    return max(0, remaining - pending_offers)


def purchase_ticket(event_id: int, user_id: int) -> int:
    """BR-3.2, BR-3.4: Satışa açık kontenjan üzerinden bilet oluşturur."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")

    try:
        validate_sales_open(event_id)

        remaining = get_available_capacity(event_id)

        if remaining <= 0:
            raise ValueError("Kontenjan dolu. Bilet satın alınamadı.")

        user_ticket_count = count_user_tickets_for_event(user_id, event_id)

        if user_ticket_count >= MAX_TICKETS_PER_USER_PER_EVENT:
            raise ValueError(
                "Bu etkinlik için bilet satın alma limitinize ulaştınız (en fazla 2 bilet)."
            )

        cursor = db.execute(
            """
            INSERT INTO tickets (event_id, user_id, status, created_at)
            VALUES (?, ?, ?, datetime('now'))
            """,
            (event_id, user_id, "paid"),
        )

        db.commit()
        return cursor.lastrowid

    except Exception:
        db.rollback()
        raise


def cancel_ticket(ticket_id: int) -> None:
    """BR-3.4: Bileti iptal eder ve boşalan yeri sıradaki kullanıcıya sunar."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")

    try:
        ticket = db.execute(
            """
            SELECT event_id, status
            FROM tickets
            WHERE id = ?
            """,
            (ticket_id,),
        ).fetchone()

        if ticket is None:
            raise ValueError("Bilet bulunamadı.")

        if ticket["status"] == CANCELLED_STATUS:
            raise ValueError("Bu bilet zaten iptal edilmiş.")

        db.execute(
            """
            UPDATE tickets
            SET status = ?
            WHERE id = ?
            """,
            (CANCELLED_STATUS, ticket_id),
        )

        if ticket["status"] in ACTIVE_TICKET_STATUSES:
            create_waitlist_offer(
                ticket["event_id"],
                WAITLIST_OFFER_DURATION_MINUTES,
            )

        db.commit()

    except Exception:
        db.rollback()
        raise


def reserve_ticket(event_id: int, user_id: int) -> int:
    """BR-3.4, US #211: Satışa açık kontenjan üzerinden rezervasyon oluşturur."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")

    try:
        validate_sales_open(event_id)

        remaining = get_available_capacity(event_id)

        if remaining <= 0:
            raise ValueError("Kontenjan dolu. Rezervasyon yapılamadı.")

        user_ticket_count = count_user_tickets_for_event(user_id, event_id)

        if user_ticket_count >= MAX_TICKETS_PER_USER_PER_EVENT:
            raise ValueError("Bu etkinlik için bilet limitinize ulaştınız (en fazla 2).")

        cursor = db.execute(
            """
            INSERT INTO tickets (event_id, user_id, status, created_at)
            VALUES (?, ?, 'reserved', datetime('now'))
            """,
            (event_id, user_id),
        )

        db.commit()
        return cursor.lastrowid

    except Exception:
        db.rollback()
        raise


def cancel_expired_reservations() -> int:
    """15 dakikadan eski, ödenmemiş (reserved) biletleri iptal eder (US #211)."""
    db = get_db()
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=PAYMENT_TIMEOUT_MINUTES)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    cursor = db.execute(
        """
        UPDATE tickets
        SET status = 'cancelled'
        WHERE status = 'reserved'
          AND created_at < ?
        """,
        (cutoff,),
    )
    db.commit()
    return cursor.rowcount


def confirm_reservation(ticket_id: int) -> None:
    """Ödeme başarılı olunca reserved bileti paid yapar."""
    db = get_db()
    db.execute(
        "UPDATE tickets SET status = 'paid' WHERE id = ? AND status = 'reserved'", (ticket_id,)
    )
    db.commit()


def is_user_on_waitlist(user_id: int, event_id: int) -> bool:
    """Kullanıcının ilgili etkinlikte bekleme listesinde olup olmadığını kontrol eder."""
    row = (
        get_db()
        .execute(
            """
        SELECT 1 FROM waitlist
        WHERE user_id = ? AND event_id = ?
        """,
            (user_id, event_id),
        )
        .fetchone()
    )
    return row is not None


def join_waitlist(user_id: int, event_id: int) -> None:
    """BR-3.2, BR-3.4: Kullanıcıyı güvenli şekilde bekleme listesine ekler."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")

    try:
        if get_available_capacity(event_id) > 0:
            raise ValueError("Kontenjan dolu değil. Bekleme listesine gerek yok.")

        if is_user_on_waitlist(user_id, event_id):
            raise ValueError("Zaten bu etkinliğin bekleme listesindesiniz.")

        db.execute(
            """
            INSERT INTO waitlist (user_id, event_id, created_at)
            VALUES (?, ?, datetime('now'))
            """,
            (user_id, event_id),
        )

        db.commit()

    except Exception:
        db.rollback()
        raise


def get_next_waitlist_user(event_id: int) -> int | None:
    """BR-3.4: Bekleme listesindeki ilk kullanıcıyı döndürür."""
    row = (
        get_db()
        .execute(
            """
        SELECT user_id
        FROM waitlist
        WHERE event_id = ?
        ORDER BY created_at ASC, id ASC
        LIMIT 1
        """,
            (event_id,),
        )
        .fetchone()
    )

    return row["user_id"] if row is not None else None


def create_waitlist_offer(event_id: int, offer_duration_minutes: int) -> int | None:
    """BR-3.4: İlk uygun kullanıcıya kontenjan teklifi oluşturur.

    İşlemin commit veya rollback yönetimi çağıran servise aittir.
    """
    if offer_duration_minutes <= 0:
        raise ValueError("Teklif süresi pozitif olmalıdır.")

    db = get_db()

    if get_available_capacity(event_id) <= 0:
        return None

    user = db.execute(
        """
        SELECT w.user_id
        FROM waitlist AS w
        INNER JOIN users AS u ON u.id = w.user_id
        WHERE w.event_id = ?
          AND NOT EXISTS (
              SELECT 1
              FROM waitlist_offers AS o
              WHERE o.event_id = w.event_id
                AND o.user_id = w.user_id
                AND o.status = 'pending'
          )
        ORDER BY w.created_at ASC, w.id ASC
        LIMIT 1
        """,
        (event_id,),
    ).fetchone()

    if user is None:
        return None

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=offer_duration_minutes)

    cursor = db.execute(
        """
        INSERT INTO waitlist_offers (
            event_id, user_id, status, created_at, expires_at
        )
        VALUES (?, ?, 'pending', ?, ?)
        """,
        (
            event_id,
            user["user_id"],
            now.strftime("%Y-%m-%d %H:%M:%S"),
            expires_at.strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )

    return cursor.lastrowid


def get_waitlist_offers(user_id: int) -> list[dict]:
    """BR-3.4: Kullanıcının geçerli bekleme listesi tekliflerini döndürür."""
    rows = (
        get_db()
        .execute(
            """
        SELECT id, event_id, user_id, status, created_at, expires_at
        FROM waitlist_offers
        WHERE user_id = ?
          AND status = 'pending'
          AND expires_at > datetime('now')
        ORDER BY created_at ASC, id ASC
        """,
            (user_id,),
        )
        .fetchall()
    )

    return [dict(row) for row in rows]


def _validate_waitlist_offer(offer_id: int, user_id: int):
    """BR-3.4: Teklifin sahipliğini, durumunu ve süresini doğrular."""
    offer = (
        get_db()
        .execute(
            """
        SELECT *
        FROM waitlist_offers
        WHERE id = ? AND user_id = ?
        """,
            (offer_id, user_id),
        )
        .fetchone()
    )

    if offer is None:
        raise ValueError("Teklif bulunamadı.")

    if offer["status"] != "pending":
        raise ValueError("Bu teklif artık aktif değil.")

    expires_at = datetime.fromisoformat(offer["expires_at"])
    expires_at = expires_at.replace(tzinfo=timezone.utc)

    if expires_at <= datetime.now(timezone.utc):
        raise ValueError("Teklifin süresi dolmuş.")

    return offer


def decline_waitlist_offer(
    offer_id: int,
    user_id: int,
    offer_duration_minutes: int,
) -> int | None:
    """BR-3.4: Teklifi reddeder ve sıradaki kullanıcıya devreder."""
    if offer_duration_minutes <= 0:
        raise ValueError("Teklif süresi pozitif olmalıdır.")

    db = get_db()
    db.execute("BEGIN IMMEDIATE")

    try:
        offer = _validate_waitlist_offer(offer_id, user_id)
        event_id = offer["event_id"]

        db.execute(
            """
            UPDATE waitlist_offers
            SET status = 'declined',
                responded_at = datetime('now')
            WHERE id = ?
            """,
            (offer_id,),
        )

        db.execute(
            """
            DELETE FROM waitlist
            WHERE user_id = ? AND event_id = ?
            """,
            (user_id, event_id),
        )

        next_offer_id = create_waitlist_offer(
            event_id,
            offer_duration_minutes,
        )

        db.commit()

        return next_offer_id

    except Exception:
        db.rollback()
        raise


def expire_waitlist_offers(offer_duration_minutes: int) -> int:
    """BR-3.4: Süresi dolan teklifleri sıradaki kullanıcılara devreder."""
    if offer_duration_minutes <= 0:
        raise ValueError("Teklif süresi pozitif olmalıdır.")

    db = get_db()
    db.execute("BEGIN IMMEDIATE")

    try:
        expired_offers = db.execute(
            """
            SELECT id, user_id, event_id
            FROM waitlist_offers
            WHERE status = 'pending'
              AND expires_at <= datetime('now')
            ORDER BY expires_at ASC, id ASC
            """
        ).fetchall()

        for offer in expired_offers:
            db.execute(
                """
                UPDATE waitlist_offers
                SET status = 'expired',
                    responded_at = datetime('now')
                WHERE id = ?
                """,
                (offer["id"],),
            )

            db.execute(
                """
                DELETE FROM waitlist
                WHERE user_id = ? AND event_id = ?
                """,
                (offer["user_id"], offer["event_id"]),
            )

        for offer in expired_offers:
            create_waitlist_offer(
                offer["event_id"],
                offer_duration_minutes,
            )

        db.commit()

        return len(expired_offers)

    except Exception:
        db.rollback()
        raise


def accept_waitlist_offer(offer_id: int, user_id: int) -> int:
    """BR-3.4: Ücretsiz etkinlik teklifini kabul eder ve bilet oluşturur."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")

    try:
        offer = _validate_waitlist_offer(offer_id, user_id)
        event_id = offer["event_id"]

        event = db.execute(
            """
            SELECT price, status
            FROM events
            WHERE id = ?
            """,
            (event_id,),
        ).fetchone()

        if event is None:
            raise ValueError("Etkinlik bulunamadı.")

        if event["status"] != "published":
            raise ValueError("Etkinlik bilet satışına açık değil.")

        validate_sales_open(event_id)

        if event["price"] != 0:
            raise ValueError("Ücretli etkinlik için ödeme gereklidir.")

        if get_remaining_capacity(event_id) <= 0:
            raise ValueError("Etkinlik kontenjanı dolu.")

        if count_user_tickets_for_event(user_id, event_id) >= MAX_TICKETS_PER_USER_PER_EVENT:
            raise ValueError("Bilet satın alma limitine ulaşıldı.")

        cursor = db.execute(
            """
            INSERT INTO tickets (
                event_id, user_id, status, created_at
            )
            VALUES (?, ?, 'paid', datetime('now'))
            """,
            (event_id, user_id),
        )

        ticket_id = cursor.lastrowid

        db.execute(
            """
            UPDATE waitlist_offers
            SET status = 'accepted',
                responded_at = datetime('now')
            WHERE id = ?
            """,
            (offer_id,),
        )

        db.execute(
            """
            DELETE FROM waitlist
            WHERE user_id = ? AND event_id = ?
            """,
            (user_id, event_id),
        )

        db.commit()

        return ticket_id

    except Exception:
        db.rollback()
        raise


def validate_sales_open(event_id: int) -> None:
    """Etkinlik başlangıcına 1 saatten az kaldıysa satışı engeller (BR-3.3).

    Kural ihlalinde Türkçe mesajlı ValueError fırlatır.
    """
    db = get_db()
    row = db.execute("SELECT start_time FROM events WHERE id = ?", (event_id,)).fetchone()

    if not row or not row["start_time"]:
        raise ValueError("Etkinlik başlangıç zamanı bulunamadı.")

    # start_time ISO formatında bekleniyor (ör: 2026-12-15T14:00)
    # start_time ISO formatında bekleniyor (ör: 2026-12-15T14:00)
    try:
        start_dt = datetime.fromisoformat(row["start_time"].replace("Z", "+00:00"))
    except ValueError as err:
        raise ValueError("Etkinlik başlangıç zamanı geçersiz.") from err

    now = datetime.now(timezone.utc)
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)

    time_left = start_dt - now
    if time_left < timedelta(minutes=SALES_CLOSE_MINUTES):
        raise ValueError("Bilet satışları etkinlik başlangıcından 1 saat önce kapanmıştır.")


def validate_and_use_ticket(qr_code: str) -> dict:
    """QR kod ile bileti doğrular ve giriş kaydı oluşturur (BR-3.6, 3.7).

    Başarılıysa bilet bilgilerini döner, aksi halde ValueError fırlatır.
    Daha önce kullanılmış veya geçersiz biletleri engeller.
    """
    db = get_db()
    ticket = db.execute(
        """
        SELECT id, event_id, user_id, status, qr_code
        FROM tickets
        WHERE qr_code = ?
        """,
        (qr_code,),
    ).fetchone()

    if not ticket:
        raise ValueError("Geçersiz QR kod. Bilet bulunamadı.")

    if ticket["status"] == "used":
        raise ValueError("Bu bilet daha önce kullanılmış.")

    if ticket["status"] != "paid":
        raise ValueError("Bilet geçerli değil veya ödenmemiş.")

    # Giriş kaydı: status'u used yap
    db.execute(
        "UPDATE tickets SET status = 'used' WHERE id = ?",
        (ticket["id"],),
    )
    db.commit()

    return {
        "ticket_id": ticket["id"],
        "event_id": ticket["event_id"],
        "user_id": ticket["user_id"],
        "status": "used",
    }



def get_event_for_ticket_page(event_id: int) -> dict | None:
    """Bilet seçim sayfası için etkinlik, salon ve satış uygunluk bilgisini döner."""
    db = get_db()
    row = db.execute(
        """
        SELECT e.id, e.title, e.category, e.start_time, e.end_time,
               e.capacity, e.price, e.status,
               v.name AS venue_name, v.address AS venue_address
        FROM events e
        LEFT JOIN venues v ON e.venue_id = v.id
        WHERE e.id = ?
        """,
        (event_id,),
    ).fetchone()
    if row is None:
        return None

    remaining = max(0, int(row["capacity"]) - count_active_tickets(event_id))
    can_purchase = row["status"] == "published" and remaining > 0
    if can_purchase:
        try:
            validate_sales_open(event_id)
        except ValueError:
            can_purchase = False

    location = row["venue_name"] or "Henüz belirtilmedi"
    if row["venue_address"]:
        location = f"{location} ({row['venue_address']})"

    return {
        "id": row["id"],
        "title": row["title"],
        "description": f"{row['category']} etkinliği",
        "date": row["start_time"],
        "location": location,
        "price": row["price"],
        "capacity": row["capacity"],
        "remaining_tickets": remaining,
        "status": row["status"],
        "can_purchase": can_purchase,
    }
