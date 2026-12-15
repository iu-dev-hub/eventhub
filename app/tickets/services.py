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


def purchase_ticket(event_id: int, user_id: int) -> int:
    """Etkinlik için bilet satın alır; kontenjan doluysa hata fırlatır (BR-3.2)."""
    db = get_db()
    validate_sales_open(event_id)

    # Kontenjan kontrolü (Kalan kontenjan 0 veya daha azsa engelle)
    remaining = get_remaining_capacity(event_id)
    if remaining <= 0:
        raise ValueError("Kontenjan dolu. Bilet satın alınamadı.")

    # US #208 — Kullanıcı başına limit kontrolü
    user_ticket_count = count_user_tickets_for_event(user_id, event_id)
    if user_ticket_count >= MAX_TICKETS_PER_USER_PER_EVENT:
        raise ValueError(
            "Bu etkinlik için bilet satın alma limitinize ulaştınız (en fazla 2 bilet)."
        )

    # Yeni bilet kaydı oluştur (aktif statüde: paid)
    cursor = db.execute(
        """
        INSERT INTO tickets (event_id, user_id, status, created_at)
        VALUES (?, ?, ?, datetime('now'))
        """,
        (event_id, user_id, "paid"),
    )
    db.commit()
    return cursor.lastrowid


def cancel_ticket(ticket_id: int) -> None:
    """Bilet durumunu cancelled yaparak kontenjanı serbest bırakır."""
    db = get_db()

    # Biletin varlığı ve mevcut durum kontrolü
    ticket_row = db.execute("SELECT status FROM tickets WHERE id = ?", (ticket_id,)).fetchone()

    if not ticket_row:
        raise ValueError("Bilet bulunamadı.")

    if ticket_row["status"] == CANCELLED_STATUS:
        raise ValueError("Bu bilet zaten iptal edilmiş.")

    # Durumu iptal olarak güncelle
    db.execute(
        "UPDATE tickets SET status = ? WHERE id = ?",
        (CANCELLED_STATUS, ticket_id),
    )
    db.commit()


def reserve_ticket(event_id: int, user_id: int) -> int:
    """Ücretli etkinlik için 15 dakikalık geçici rezervasyon oluşturur (US #211)."""
    db = get_db()
    validate_sales_open(event_id)

    remaining = get_remaining_capacity(event_id)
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
    """Kullanıcıyı etkinliğin bekleme listesine ekler (US #235).

    Zaten listede ise ValueError fırlatır.
    """
    if get_remaining_capacity(event_id) > 0:
        raise ValueError("Kontenjan dolu değil. Bekleme listesine gerek yok.")

    if is_user_on_waitlist(user_id, event_id):
        raise ValueError("Zaten bu etkinliğin bekleme listesindesiniz.")

    db = get_db()
    db.execute(
        """
        INSERT INTO waitlist (user_id, event_id, created_at)
        VALUES (?, ?, datetime('now'))
        """,
        (user_id, event_id),
    )
    db.commit()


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
