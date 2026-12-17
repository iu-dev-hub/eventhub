import math
import sqlite3
from datetime import datetime, timedelta, timezone

from app.accounts import services as accounts_services


def validate_event_creation(title, category, venue, start_time, end_time, capacity, price):
    """Etkinlik oluşturma formundan gelen verileri iş kurallarına göre doğrular."""
    errors = []
    hall_capacity = 100  # Sprint 1 prototipi için sabit kapasite

    # 1. Zorunlu alan kontrolü (TG-21'deki tüm alanlar eklendi)
    if not all([title, category, venue, start_time, end_time, capacity, price]):
        errors.append("Lütfen tüm zorunlu alanları doldurun.")
        return False, errors

    # 2. Sayısal değer dönüşümleri (TG-22)
    try:
        cap_val = int(capacity)
        price_val = float(price)
    except ValueError:
        errors.append("Kapasite ve fiyat geçerli sayısal değerler olmalıdır.")
        return False, errors

    # 3. Mantıksal kontroller (BR-2.2, BR-2.3 vb.)
    if cap_val < 1:
        errors.append("Etkinlik kapasitesi en az 1 olmalıdır.")

    if cap_val > hall_capacity:
        errors.append(
            f"Etkinlik kapasitesi ({cap_val}), salon kapasitesini ({hall_capacity}) aşamaz."
        )

    if price_val < 0:
        errors.append("Bilet fiyatı negatif olamaz.")

    if errors:
        return False, errors

    # 4. Başarılı durum ve ücretsiz etkinlik mesajı (TG-22)
    success_msg = "Etkinlik bilgileri doğrulandı. (Kayıt işlemi Sprint 2'de yapılacaktır.)"
    if price_val == 0:
        success_msg = (
            "Ücretsiz etkinlik doğrulaması başarılı. (Kayıt işlemi Sprint 2'de yapılacaktır.)"
        )

    return True, [success_msg]


MAX_VENUE_NAME_LENGTH = 100


def create_venue(db, name, address, capacity):
    """Yeni salon kaydeder (BR-2.1, TG-41).

    Yetki kontrolü route katmanında (role_required("admin")) yapılır.
    Dönüş: (True, venue_dict, []) veya (False, None, [hata mesajları]).
    Hata durumlarında veritabanına kayıt yazılmaz.
    """
    errors = []
    name = str(name or "").strip()
    address = str(address or "").strip()

    if not name or not address or capacity is None or str(capacity).strip() == "":
        return False, None, ["Salon adı, adresi ve kapasitesi zorunludur."]

    if len(name) > MAX_VENUE_NAME_LENGTH:
        errors.append(f"Salon adı en fazla {MAX_VENUE_NAME_LENGTH} karakter olabilir.")

    try:
        if isinstance(capacity, bool):
            raise ValueError
        cap_val = int(str(capacity).strip())
    except ValueError:
        errors.append("Salon kapasitesi geçerli bir tam sayı olmalıdır.")
    else:
        if cap_val < 1:
            errors.append("Salon kapasitesi en az 1 olmalıdır.")

    if errors:
        return False, None, errors

    if db.execute("SELECT 1 FROM venues WHERE name = ?", (name,)).fetchone():
        return False, None, ["Bu isimde bir salon zaten mevcut."]

    cursor = db.execute(
        "INSERT INTO venues (name, address, capacity) VALUES (?, ?, ?)",
        (name, address, cap_val),
    )
    db.commit()
    venue = {"id": cursor.lastrowid, "name": name, "address": address, "capacity": cap_val}
    return True, venue, []


def get_all_venues():
    """Tüm salonları veritabanından çeker ve isme göre sıralı liste olarak döndürür."""
    from app.core.db import get_db

    db = get_db()

    # try-except bloğu tamamen kaldırıldı, hata oluşursa doğal olarak fırlatılacak.
    # Emircan'ın isteği üzerine sıralama için ORDER BY name eklendi.
    venues = db.execute("SELECT id, name, address, capacity FROM venues ORDER BY name").fetchall()
    return venues


def get_venue(db, venue_id):
    """Tek salonu kimliğine göre sözlük olarak döndürür; yoksa None döner."""
    if isinstance(venue_id, bool) or not isinstance(venue_id, int) or venue_id < 1:
        return None
    row = db.execute(
        "SELECT id, name, address, capacity FROM venues WHERE id = ?",
        (venue_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def update_venue(db, venue_id, name, address, capacity):
    """Mevcut salonu günceller (BR-2.1, BR-2.3).

    Yetki kontrolü route katmanında (güncel admin) yapılır.
    Dönüş: (True, venue_dict, []) veya (False, None, [hata mesajları]).
    Geçersiz işlemlerde veya veritabanı hatasında kayıt değiştirilmez.
    """
    if isinstance(venue_id, bool) or not isinstance(venue_id, int) or venue_id < 1:
        return False, None, ["Geçersiz salon kimliği."]

    existing = get_venue(db, venue_id)
    if existing is None:
        return False, None, ["Salon bulunamadı."]

    errors = []
    clean_name = str(name or "").strip()
    clean_address = str(address or "").strip()

    if not clean_name or not clean_address or capacity is None or str(capacity).strip() == "":
        return False, None, ["Salon adı, adresi ve kapasitesi zorunludur."]

    if len(clean_name) > MAX_VENUE_NAME_LENGTH:
        errors.append(f"Salon adı en fazla {MAX_VENUE_NAME_LENGTH} karakter olabilir.")

    cap_val = None
    try:
        if isinstance(capacity, bool):
            raise ValueError
        cap_val = int(str(capacity).strip())
    except ValueError:
        errors.append("Salon kapasitesi geçerli bir tam sayı olmalıdır.")
    else:
        if cap_val < 1:
            errors.append("Salon kapasitesi en az 1 olmalıdır.")

    if errors:
        return False, None, errors

    if db.execute(
        "SELECT 1 FROM venues WHERE name = ? AND id != ?",
        (clean_name, venue_id),
    ).fetchone():
        return False, None, ["Bu isimde bir salon zaten mevcut."]

    max_event_row = db.execute(
        "SELECT MAX(capacity) AS max_cap FROM events WHERE venue_id = ?",
        (venue_id,),
    ).fetchone()
    max_event_cap = max_event_row["max_cap"] if max_event_row is not None else None
    if max_event_cap is not None and cap_val < max_event_cap:
        return (
            False,
            None,
            [
                f"Salon kapasitesi ({cap_val}), bu salona bağlı mevcut etkinliklerin "
                f"kapasitesinden ({max_event_cap}) küçük olamaz."
            ],
        )

    try:
        db.execute(
            "UPDATE venues SET name = ?, address = ?, capacity = ? WHERE id = ?",
            (clean_name, clean_address, cap_val, venue_id),
        )
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        return False, None, ["Bu isimde bir salon zaten mevcut."]
    except sqlite3.Error:
        db.rollback()
        return False, None, ["Salon güncellenirken veritabanı hatası oluştu."]

    return True, get_venue(db, venue_id), []


def delete_venue(db, venue_id):
    """Hiçbir etkinliğe bağlı olmayan salonu güvenli şekilde siler (BR-2.1).

    Bağlı etkinliği bulunan salonlar fiziksel olarak silinmez; etkinlik,
    bilet, rezervasyon ve ödeme kayıtları korunur.
    """
    if isinstance(venue_id, bool) or not isinstance(venue_id, int) or venue_id < 1:
        return False, ["Geçersiz salon kimliği."]

    if get_venue(db, venue_id) is None:
        return False, ["Salon bulunamadı."]

    linked_count = db.execute(
        "SELECT COUNT(*) FROM events WHERE venue_id = ?",
        (venue_id,),
    ).fetchone()[0]
    if linked_count > 0:
        return False, ["Bu salona bağlı etkinlikler bulunduğu için salon silinemez."]

    try:
        cursor = db.execute("DELETE FROM venues WHERE id = ?", (venue_id,))
        if cursor.rowcount != 1:
            db.rollback()
            return False, ["Salon bulunamadı."]
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        return False, ["Bu salona bağlı kayıtlar bulunduğu için salon silinemez."]
    except sqlite3.Error:
        db.rollback()
        return False, ["Salon silinirken veritabanı hatası oluştu."]

    return True, []


class EventPermissionError(PermissionError):
    """Kullanıcı taslak etkinlik oluşturmaya yetkili değil (BR-1.5)."""


_EVENT_COLUMNS = (
    "id, title, category, venue_id, start_time, end_time, capacity, price, status, organizer_id"
)
_PERMISSION_MSG = "Etkinlik oluşturmak için yönetici onaylı organizatör olmalısınız."
ORGANIZER_APPROVAL_COLUMN = "organizer_approved"
_DB_ERROR_MSG = "Etkinlik kaydedilirken bir veritabanı hatası oluştu. Lütfen tekrar deneyin."


def is_approved_organizer(user_id: int, db=None) -> bool:
    """Kullanıcının yönetici onaylı organizatör olup olmadığını döndürür (BR-1.5, TG-118).

    Güvenli varsayılan: Accounts ekibinin kalıcı organizatör onay mekanizması henüz
    tamamlanmadığından, `app.accounts.services.is_approved_organizer` tanımlı değilse ve
    `users.organizer_approved` sütunu şemada yoksa her zaman False döner (yetki reddedilir).
    Accounts servisi eklendiğinde doğrulama doğrudan o servise delege edilir.
    """
    if not user_id or isinstance(user_id, bool) or not isinstance(user_id, int):
        return False
    if db is None:
        from app.core.db import get_db

        db = get_db()

    accounts_checker = getattr(accounts_services, "is_approved_organizer", None)
    if callable(accounts_checker):
        return bool(accounts_checker(user_id, db))

    columns = {r["name"] for r in db.execute("PRAGMA table_info(users)").fetchall()}
    if ORGANIZER_APPROVAL_COLUMN not in columns:
        return False
    row = db.execute(
        f"SELECT role, {ORGANIZER_APPROVAL_COLUMN} AS approved FROM users WHERE id = ? LIMIT 1",
        (user_id,),
    ).fetchone()
    return row is not None and row["role"] == "organizer" and bool(row["approved"])


def _parse_form_datetime(value):
    try:
        return datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None


def create_draft_event(
    db,
    organizer_id,
    title,
    category,
    venue,
    start_time,
    end_time,
    capacity,
    price,
    *,
    venue_id=None,
):
    """Etkinliği `draft` durumunda kaydeder (TG-118, PB-08; BR-1.5, BR-2.2, BR-2.3).

    - Yetki: `organizer_id` Accounts üzerinden doğrulanır; kullanıcı yönetici onaylı
      organizatör değilse `EventPermissionError` fırlatılır ve kayıt yazılmaz.
    - Salon: formdan gelen `venue_id` (TG-119/TG-121) verilirse salon `venues.id` ile bulunur;
      verilmezse `venue` salon adıyla aranır. Etkinlik kapasitesi gerçek salon kapasitesiyle
      karşılaştırılır.
    - `organizer_id` istek verisinden değil, oturumdan (g.user_id) verilmelidir.
    - Durum her zaman `draft`'tır. Veritabanı hatalarında işlem geri alınır.

    Dönüş: (True, event_dict, []) veya (False, None, [hata mesajları]).
    """
    if not is_approved_organizer(organizer_id, db):
        raise EventPermissionError(_PERMISSION_MSG)

    title = str(title or "").strip()
    category = str(category or "").strip()
    venue = str(venue or "").strip()
    venue_id_s = str(venue_id if venue_id is not None else "").strip()
    start_time = str(start_time or "").strip()
    end_time = str(end_time or "").strip()
    capacity_s = str(capacity if capacity is not None else "").strip()
    price_s = str(price if price is not None else "").strip()

    if not all([title, category, venue or venue_id_s, start_time, end_time, capacity_s, price_s]):
        return False, None, ["Lütfen tüm zorunlu alanları doldurun."]

    errors = []
    try:
        if isinstance(capacity, bool):
            raise ValueError
        cap_val = int(capacity_s)
    except ValueError:
        cap_val = None
        errors.append("Etkinlik kapasitesi geçerli bir tam sayı olmalıdır.")
    try:
        price_val = float(price_s)
        if not math.isfinite(price_val):
            raise ValueError
    except ValueError:
        price_val = None
        errors.append("Bilet fiyatı geçerli bir sayı olmalıdır.")
    if errors:
        return False, None, errors

    start_dt = _parse_form_datetime(start_time)
    end_dt = _parse_form_datetime(end_time)
    if start_dt is None or end_dt is None:
        errors.append("Başlangıç ve bitiş zamanı geçerli bir tarih olmalıdır.")
    elif end_dt <= start_dt:
        errors.append("Bitiş zamanı başlangıç zamanından sonra olmalıdır.")
    if cap_val < 1:
        errors.append("Etkinlik kapasitesi en az 1 olmalıdır.")
    if price_val < 0:
        errors.append("Bilet fiyatı negatif olamaz.")

    try:
        if venue_id_s:
            venue_row = None
            if venue_id_s.isascii() and venue_id_s.isdigit():
                venue_row = db.execute(
                    "SELECT id, capacity FROM venues WHERE id = ?", (int(venue_id_s),)
                ).fetchone()
        else:
            venue_row = db.execute(
                "SELECT id, capacity FROM venues WHERE name = ?", (venue,)
            ).fetchone()
        if venue_row is None:
            errors.append("Seçilen salon bulunamadı.")
        elif cap_val > venue_row["capacity"]:
            errors.append(
                f"Etkinlik kapasitesi ({cap_val}), salon kapasitesini "
                f"({venue_row['capacity']}) aşamaz."
            )
        if errors:
            return False, None, errors

        cursor = db.execute(
            "INSERT INTO events (title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?)",
            (
                title,
                category,
                venue_row["id"],
                start_time,
                end_time,
                cap_val,
                price_val,
                organizer_id,
            ),
        )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        return False, None, [_DB_ERROR_MSG]

    return True, get_event(db, cursor.lastrowid), []


def update_draft_event(
    db,
    event_id,
    organizer_id,
    title,
    category,
    start_time,
    end_time,
    capacity,
    price,
    *,
    venue_id=None,
):
    """Onaylı etkinlik sahibinin kendi taslak etkinliğini günceller (BR-1.5, BR-2.2–2.4).

    İptal edilmiş ve yayınlanmış etkinlikler düzenlenemez; çakışma kontrolünde
    düzenlenen etkinliğin kendi kaydı hariç tutulur.
    """
    if isinstance(event_id, bool) or not isinstance(event_id, int) or event_id < 1:
        return False, None, ["Geçersiz etkinlik kimliği."]

    permission_msg = (
        "Etkinliği düzenlemek için yönetici onaylı etkinlik sahibi organizatör olmalısınız."
    )
    if not is_approved_organizer(organizer_id, db):
        raise EventPermissionError(permission_msg)

    event = get_event(db, event_id)
    if event is None:
        return False, None, ["Etkinlik bulunamadı."]

    if event["organizer_id"] != organizer_id:
        raise EventPermissionError(permission_msg)

    if event["status"] == "cancelled":
        return False, None, ["İptal edilmiş etkinlikler düzenlenemez."]
    if event["status"] == "published":
        return False, None, ["Yayınlanmış etkinlikler PO onayı olmadan düzenlenemez."]
    if event["status"] != "draft":
        return False, None, ["Yalnızca taslak etkinlikler düzenlenebilir."]

    clean_title = str(title or "").strip()
    clean_category = str(category or "").strip()
    clean_start = str(start_time or "").strip()
    clean_end = str(end_time or "").strip()
    venue_id_s = "" if venue_id is None else str(venue_id).strip()
    cap_s = "" if capacity is None else str(capacity).strip()
    price_s = "" if price is None else str(price).strip()

    if not all([clean_title, clean_category, venue_id_s, clean_start, clean_end, cap_s, price_s]):
        return False, None, ["Lütfen tüm zorunlu alanları doldurun."]

    errors = []
    cap_val = None
    price_val = None
    try:
        if isinstance(capacity, bool):
            raise ValueError
        cap_val = int(cap_s)
    except ValueError:
        errors.append("Etkinlik kapasitesi geçerli bir tam sayı olmalıdır.")
    try:
        if isinstance(price, bool):
            raise ValueError
        price_val = float(price_s)
        if not math.isfinite(price_val):
            raise ValueError
    except ValueError:
        errors.append("Bilet fiyatı geçerli bir sayı olmalıdır.")
    if errors:
        return False, None, errors

    start_dt = _parse_form_datetime(clean_start)
    end_dt = _parse_form_datetime(clean_end)
    if start_dt is None or end_dt is None:
        errors.append("Başlangıç ve bitiş zamanı geçerli bir tarih olmalıdır.")
    elif end_dt <= start_dt:
        errors.append("Bitiş zamanı başlangıç zamanından sonra olmalıdır.")
    if cap_val < 1:
        errors.append("Etkinlik kapasitesi en az 1 olmalıdır.")
    if price_val < 0:
        errors.append("Bilet fiyatı negatif olamaz.")

    try:
        venue_row = None
        if venue_id_s.isascii() and venue_id_s.isdigit():
            venue_row = db.execute(
                "SELECT id, capacity FROM venues WHERE id = ?",
                (int(venue_id_s),),
            ).fetchone()
        if venue_row is None:
            errors.append("Seçilen salon bulunamadı.")
        elif cap_val > venue_row["capacity"]:
            errors.append(
                f"Etkinlik kapasitesi ({cap_val}), salon kapasitesini "
                f"({venue_row['capacity']}) aşamaz."
            )
        if errors:
            return False, None, errors

        # BR-2.4: Aynı salonda yayınlanmış etkinliklerle çakışma (kendi kaydı hariç)
        published_events = db.execute(
            """
            SELECT id, start_time, end_time
            FROM events
            WHERE venue_id = ? AND status = 'published' AND id != ?
            """,
            (venue_row["id"], event_id),
        ).fetchall()
        for other in published_events:
            other_start = _parse_form_datetime(other["start_time"])
            other_end = _parse_form_datetime(other["end_time"])
            if other_start is None or other_end is None:
                continue
            try:
                if start_dt < other_end and end_dt > other_start:
                    return (
                        False,
                        None,
                        ["Aynı salonda bu saatlerde yayınlanmış başka bir etkinlik var."],
                    )
            except TypeError:
                return False, None, ["Etkinliklerin saat dilimi bilgileri uyumsuz."]

        cursor = db.execute(
            """
            UPDATE events
            SET title = ?, category = ?, venue_id = ?, start_time = ?,
                end_time = ?, capacity = ?, price = ?
            WHERE id = ? AND organizer_id = ? AND status = 'draft'
            """,
            (
                clean_title,
                clean_category,
                venue_row["id"],
                clean_start,
                clean_end,
                cap_val,
                price_val,
                event_id,
                organizer_id,
            ),
        )
        if cursor.rowcount != 1:
            db.rollback()
            return False, None, ["Yalnızca taslak etkinlikler düzenlenebilir."]
        db.commit()
    except sqlite3.Error:
        db.rollback()
        return False, None, ["Etkinlik güncellenirken bir veritabanı hatası oluştu."]

    return True, get_event(db, event_id), []


def _table_exists(db, table_name: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def get_event_deletion_blocker(db, event_id):
    """BR-2.7: Etkinliğin fiziksel silinmesini engelleyen bağlı kayıt varsa mesaj döndürür.

    Salt okunur çalışır; bilet, rezervasyon, koltuk, ödeme veya bekleme listesi
    tablolarında hiçbir değişiklik yapmaz.
    """
    if isinstance(event_id, bool) or not isinstance(event_id, int) or event_id < 1:
        return "Geçersiz etkinlik kimliği."

    if _table_exists(db, "tickets"):
        if db.execute("SELECT 1 FROM tickets WHERE event_id = ? LIMIT 1", (event_id,)).fetchone():
            return "Bilet kaydı bulunan etkinlikler silinemez; bunun yerine iptal edilebilir."

    if _table_exists(db, "reservations"):
        if db.execute(
            "SELECT 1 FROM reservations WHERE event_id = ? LIMIT 1", (event_id,)
        ).fetchone():
            return (
                "Rezervasyon veya ödeme kaydı bulunan etkinlikler silinemez; "
                "bunun yerine iptal edilebilir."
            )

    if _table_exists(db, "reservation_seats"):
        if db.execute(
            "SELECT 1 FROM reservation_seats WHERE event_id = ? LIMIT 1", (event_id,)
        ).fetchone():
            return (
                "Rezervasyon veya ödeme kaydı bulunan etkinlikler silinemez; "
                "bunun yerine iptal edilebilir."
            )

    if _table_exists(db, "seats"):
        if db.execute(
            "SELECT 1 FROM seats WHERE event_id = ? AND status IN ('locked', 'sold') LIMIT 1",
            (event_id,),
        ).fetchone():
            return (
                "Koltuk kilidi veya satışı bulunan etkinlikler silinemez; "
                "bunun yerine iptal edilebilir."
            )

    if _table_exists(db, "waitlist"):
        cols = {r["name"] for r in db.execute("PRAGMA table_info(waitlist)").fetchall()}
        if "event_id" in cols and db.execute(
            "SELECT 1 FROM waitlist WHERE event_id = ? LIMIT 1", (event_id,)
        ).fetchone():
            return "Bekleme listesi kaydı bulunan etkinlikler silinemez."

    return None


def can_safely_delete_event(db, event_id) -> bool:
    """Etkinliğin bağlı bilet/rezervasyon/ödeme kaydı olmadan silinebilirliğini döndürür."""
    return get_event_deletion_blocker(db, event_id) is None


def delete_event(db, event_id, organizer_id):
    """BR-2.7: Bileti, rezervasyonu ve ödeme ilişkisi olmayan etkinliği güvenli biçimde siler.

    - Yalnızca yönetici onaylı etkinlik sahibi organizatör silebilir (aksi durumda
      EventPermissionError fırlatılır).
    - İptal edilmiş (`cancelled`) etkinliklerin geçmiş kayıtları korunur, silinemez.
    - Bilet, rezervasyon, ödeme veya kilitli/satılmış koltuk kaydı bulunan etkinlikler
      silinemez; yayınlanmış ve biletli etkinliklerde mevcut iptal akışı kullanılır.
    - Hata durumunda rollback yapılır; diğer modüllerin tabloları değiştirilmez.

    Dönüş: (True, []) veya (False, [hata mesajları]).
    """
    if isinstance(event_id, bool) or not isinstance(event_id, int) or event_id < 1:
        return False, ["Geçersiz etkinlik kimliği."]

    permission_msg = (
        "Etkinliği silmek için yönetici onaylı etkinlik sahibi organizatör olmalısınız."
    )
    if not is_approved_organizer(organizer_id, db):
        raise EventPermissionError(permission_msg)

    try:
        event = get_event(db, event_id)
        if event is None:
            return False, ["Etkinlik bulunamadı."]

        if event["organizer_id"] != organizer_id:
            raise EventPermissionError(permission_msg)

        if event["status"] == "cancelled":
            return (
                False,
                [
                    "İptal edilmiş etkinliklerin geçmiş kayıtları korunur; "
                    "fiziksel olarak silinemez."
                ],
            )
        if event["status"] not in ("draft", "published"):
            return False, ["Bu durumdaki etkinlik fiziksel olarak silinemez."]

        blocker = get_event_deletion_blocker(db, event_id)
        if blocker is not None:
            return False, [blocker]

        cursor = db.execute(
            "DELETE FROM events "
            "WHERE id = ? AND organizer_id = ? AND status IN ('draft', 'published')",
            (event_id, organizer_id),
        )
        if cursor.rowcount != 1:
            db.rollback()
            return False, ["Etkinliğin durumu değişti; silme işlemi tamamlanamadı."]

        db.commit()
        return True, []
    except sqlite3.IntegrityError:
        db.rollback()
        return (
            False,
            ["Bağlı bilet, rezervasyon veya ödeme kayıtları bulunduğu için etkinlik silinemez."],
        )
    except sqlite3.Error:
        db.rollback()
        return False, ["Etkinlik silinirken veritabanı hatası oluştu."]


def get_event(db, event_id):
    """TG-189: Etkinliği salon bilgileriyle birlikte tek sorguda döndürür.

    Mevcut etkinlik alanlarına venue_name, venue_address ve venue_capacity eklenir.
    Etkinlik yoksa veya kimlik geçersizse None döner.
    """
    if isinstance(event_id, bool) or not isinstance(event_id, int):
        return None

    row = db.execute(
        """
        SELECT
            e.id,
            e.title,
            e.category,
            e.venue_id,
            e.start_time,
            e.end_time,
            e.capacity,
            e.price,
            e.status,
            e.organizer_id,
            v.name AS venue_name,
            v.address AS venue_address,
            v.capacity AS venue_capacity
        FROM events AS e
        LEFT JOIN venues AS v ON e.venue_id = v.id
        WHERE e.id = ?
        """,
        (event_id,),
    ).fetchone()

    return dict(row) if row else None


def get_event_detail(db, event_id, user_id=None, user_role=None):
    """TG-190: Etkinlik detayını kullanıcı rolüne göre görünürse döndürür.

    Yayınlanmış etkinlikler anonim kullanıcılar dahil herkese açıktır.
    Taslak ve iptal edilmiş etkinlikleri sadece sahibi organizatör veya admin görebilir.
    Yetkisiz erişimde ve bulunamayan etkinlikte None döner.

    user_id ve user_role, istek verisinden değil güvenilir oturumdan alınmalıdır.
    """
    event = get_event(db, event_id)
    if event is None:
        return None

    # Yayınlanmış etkinliğin detayları herkese açıktır.
    if event["status"] == "published":
        return event

    # Taslak ve iptal edilmiş etkinlikler herkese açık değildir.
    if event["status"] not in ("draft", "cancelled"):
        return None

    # Anonim veya geçersiz kullanıcı bu etkinliklere erişemez.
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        return None

    if user_role == "admin":
        return event

    if user_role == "organizer" and event["organizer_id"] == user_id:
        return event

    return None


def list_events_by_organizer(db, organizer_id):
    """Organizatörün etkinliklerini (taslaklar dahil) yeniden eskiye sıralı döndürür."""
    rows = db.execute(
        f"SELECT {_EVENT_COLUMNS} FROM events WHERE organizer_id = ? ORDER BY id DESC",
        (organizer_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _validate_event_for_publishing(db, event, *, now=None):
    """TG-173/TG-306: Yayınlama öncesi BR-2.2, BR-2.3, BR-2.4 ve BR-2.5 kontrolleri.

    Geçerli sonuç boş hata listesidir. Bu fonksiyon veritabanını değiştirmez.
    """
    errors = []

    # BR-2.2: Başlık ve kategori boş olmamalı.
    if not str(event.get("title") or "").strip():
        errors.append("Etkinlik başlığı zorunludur.")
    if not str(event.get("category") or "").strip():
        errors.append("Etkinlik kategorisi zorunludur.")

    # BR-2.2, BR-2.3: Salon mevcut olmalı; kapasite geçerli ve sınır içinde olmalı.
    venue = db.execute(
        "SELECT id, capacity FROM venues WHERE id = ?",
        (event.get("venue_id"),),
    ).fetchone()
    if venue is None:
        errors.append("Geçerli bir salon seçilmelidir.")

    try:
        if event.get("capacity") is None:
            raise ValueError
        capacity = int(str(event["capacity"]))
        if capacity < 1:
            errors.append("Etkinlik kapasitesi en az 1 olmalıdır.")
        elif venue is not None and capacity > venue["capacity"]:
            errors.append("Etkinlik kapasitesi salon kapasitesini aşamaz.")
    except (ValueError, TypeError):
        errors.append("Etkinlik kapasitesi geçerli bir tam sayı olmalıdır.")

    # BR-2.2: Fiyat 0 (ücretsiz) veya pozitif, sonlu sayı olmalı.
    try:
        if event.get("price") is None:
            raise ValueError
        price = float(event["price"])
        if not math.isfinite(price) or price < 0:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        errors.append("Bilet fiyatı sıfır veya pozitif bir sayı olmalıdır.")

    # BR-2.2: Tarihler doğru sırada ve karşılaştırılabilir olmalı.
    start = _parse_form_datetime(event.get("start_time"))
    end = _parse_form_datetime(event.get("end_time"))
    if start is None or end is None:
        errors.append("Başlangıç ve bitiş zamanı geçerli olmalıdır.")
    else:
        try:
            if end <= start:
                errors.append("Bitiş zamanı başlangıçtan sonra olmalıdır.")
        except TypeError:
            errors.append("Başlangıç ve bitiş saat dilimleri uyumsuz.")

    if errors:
        return errors

    # BR-2.5: Etkinlik en az 60 dakika önceden yayınlanmış olmalı.
    # Formdan gelen saat dilimsiz tarihler Türkiye yerel saati olarak kabul edilir.
    # Saat dilimi içeren tarihler karşılaştırmadan önce İstanbul saatine çevrilir.
    istanbul_tz = timezone(timedelta(hours=3))
    start_local = (
        start.replace(tzinfo=istanbul_tz)
        if start.tzinfo is None or start.utcoffset() is None
        else start.astimezone(istanbul_tz)
    )
    current_time = now if now is not None else datetime.now(istanbul_tz)
    current_local = (
        current_time.replace(tzinfo=istanbul_tz)
        if current_time.tzinfo is None or current_time.utcoffset() is None
        else current_time.astimezone(istanbul_tz)
    )
    if start_local < current_local + timedelta(hours=1):
        return ["Etkinlik başlangıcına en az 1 saat kala yayınlama yapılabilir."]

    # BR-2.4: Başka bir yayınlanmış etkinlikle salon ve zaman çakışması olmamalı.
    published_events = db.execute(
        """
        SELECT id, start_time, end_time
        FROM events
        WHERE venue_id = ? AND status = 'published' AND id != ?
        """,
        (event["venue_id"], event["id"]),
    ).fetchall()

    for other in published_events:
        other_start = _parse_form_datetime(other["start_time"])
        other_end = _parse_form_datetime(other["end_time"])
        if other_start is None or other_end is None:
            return ["Salondaki yayınlanmış etkinliğin tarihleri geçersiz."]
        try:
            # Birinin bittiği anda diğeri başlıyorsa çakışma sayılmaz.
            if start < other_end and end > other_start:
                return ["Aynı salonda bu saatlerde yayınlanmış başka bir etkinlik var."]
        except TypeError:
            return ["Etkinliklerin saat dilimi bilgileri uyumsuz."]

    return []


def publish_event(db, event_id, organizer_id):
    """TG-172/TG-173: Yetki ve yayınlama öncesi iş kurallarını doğrular.

    `organizer_id` doğrulanmış oturumdan gelmelidir; istek gövdesinden alınmamalıdır.
    Dönüş: (True, event_dict, []) veya (False, None, [hata mesajları]).
    Yetkisiz işlemlerde EventPermissionError fırlatılır.
    """
    # 1. Etkinlik kimliğinin geçerli olduğunu doğrula.
    if isinstance(event_id, bool) or not isinstance(event_id, int) or event_id < 1:
        return False, None, ["Geçersiz etkinlik kimliği."]

    permission_msg = (
        "Etkinliği yayınlamak için yönetici onaylı etkinlik sahibi organizatör olmalısınız."
    )

    # 2. Yayınlama isteyen kişi yönetici onaylı organizatör mü?
    if not is_approved_organizer(organizer_id, db):
        raise EventPermissionError(permission_msg)

    try:
        # 3. Etkinlik mevcut mu?
        event = get_event(db, event_id)
        if event is None:
            return False, None, ["Etkinlik bulunamadı."]

        # 4. Onaylı organizatör etkinliğin sahibi mi?
        if event["organizer_id"] != organizer_id:
            raise EventPermissionError(permission_msg)

        # TG-173: Yayınlama yalnızca taslak durumdaki etkinliklere uygulanır.
        if event["status"] != "draft":
            return False, None, ["Yalnızca taslak etkinlikler yayınlanabilir."]

        # TG-173: Eksik alan, salon kapasitesi ve zaman çakışması kontrolü.
        validation_errors = _validate_event_for_publishing(db, event)
        if validation_errors:
            return False, None, validation_errors

        # 5. Aynı etkinliği sadece taslaksa ve aynı kişiye aitse yayınla.
        cursor = db.execute(
            """
            UPDATE events
            SET status = 'published'
            WHERE id = ? AND organizer_id = ? AND status = 'draft'
            """,
            (event_id, organizer_id),
        )

        if cursor.rowcount == 0:
            db.rollback()
            return False, None, ["Yalnızca taslak etkinlikler yayınlanabilir."]

        # 6. Durum değişikliğini SQLite'a kalıcı olarak yaz.
        db.commit()
        return True, get_event(db, event_id), []

    except sqlite3.Error:
        db.rollback()
        return False, None, ["Etkinlik yayınlanırken veritabanı hatası oluştu."]


# BR-2.6: Türkçe büyük/küçük harf karşılaştırması (I/ı ve İ/i dahil).
def _events_tr_casefold(value):
    return str(value or "").replace("I", "ı").replace("İ", "i").casefold()


def search_events(db, *, q="", category="", date="", user_id=None, user_role=None):
    """Başlık, kategori ve başlangıç günüyle ara; taslak görünürlüğünü koru.

    - Anonim/katılımcı: sadece yayımlanmış etkinlikler.
    - Organizatör: kendi taslakları + tüm yayımlanmış etkinlikler.
    - Admin: tüm etkinlikler (mevcut /events/ listeleme davranışı).
    Kullanıcı girdileri SQL parametreleriyle aktarılır.
    """
    title_text = str(q or "").strip()
    category_text = str(category or "").strip()
    date_text = str(date or "").strip()

    conditions = []
    params = []

    if user_role == "organizer" and user_id:
        conditions.append("(e.organizer_id = ? OR e.status = 'published')")
        params.append(user_id)
    elif user_role != "admin":
        conditions.append("e.status = 'published'")

    if title_text or category_text:
        # SQLite'in NOCASE işlevi Türkçe I/İ/ı/i için yeterli değildir.
        db.create_function("events_tr_casefold", 1, _events_tr_casefold)

    if title_text:
        conditions.append("instr(events_tr_casefold(e.title), ?) > 0")
        params.append(_events_tr_casefold(title_text))

    if category_text:
        conditions.append("events_tr_casefold(e.category) = ?")
        params.append(_events_tr_casefold(category_text))

    if date_text:
        try:
            normalized_date = datetime.strptime(date_text, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            return []
        if normalized_date != date_text:
            return []
        conditions.append("substr(e.start_time, 1, 10) = ?")
        params.append(date_text)

    sql = (
        "SELECT e.id, e.title, e.category, e.venue_id, e.start_time, e.end_time, "
        "e.capacity, e.price, e.status, e.organizer_id, v.name AS venue_name "
        "FROM events e LEFT JOIN venues v ON e.venue_id = v.id"
    )
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY e.id DESC"
    return [dict(row) for row in db.execute(sql, params).fetchall()]


def get_event_booking_summary(db, event_id):
    """BR-2.7: Etkinliğin aktif bilet ve rezervasyon özetini döndürür.

    Salt okunur çalışır; diğer modüllerin kayıtlarını değiştirmez.
    Bilet ve rezervasyon sayıları birbirinden bağımsızdır.
    """
    if isinstance(event_id, bool) or not isinstance(event_id, int) or event_id < 1:
        return None

    if db.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone() is None:
        return None

    ticket_rows = db.execute(
        """
        SELECT status, COUNT(*) AS total
        FROM tickets
        WHERE event_id = ? AND status IN ('paid', 'reserved')
        GROUP BY status
        """,
        (event_id,),
    ).fetchall()
    reservation_rows = db.execute(
        """
        SELECT status, COUNT(*) AS total
        FROM reservations
        WHERE event_id = ? AND status IN ('confirmed', 'pending')
        GROUP BY status
        """,
        (event_id,),
    ).fetchall()

    ticket_counts = {row["status"]: row["total"] for row in ticket_rows}
    reservation_counts = {row["status"]: row["total"] for row in reservation_rows}

    paid = ticket_counts.get("paid", 0)
    reserved = ticket_counts.get("reserved", 0)
    confirmed = reservation_counts.get("confirmed", 0)
    pending = reservation_counts.get("pending", 0)

    return {
        "event_id": event_id,
        "paid_tickets": paid,
        "reserved_tickets": reserved,
        "confirmed_reservations": confirmed,
        "pending_reservations": pending,
        "has_active_bookings": any((paid, reserved, confirmed, pending)),
    }


def get_event_ticket_purchase_state(db, event, *, now=None):
    """Yayınlanmış etkinliğin Events tarafındaki bilet satışı uygunluğunu değerlendirir.

    - BR-3.3: Başlangıca 60 dakikadan az kaldıysa satış kapalı kabul edilir.
    - Bölüm 6.3: Tickets/Payments arasında birleşik ve doğrulanmış kalan kontenjan
      sözleşmesi henüz bulunmadığından kesin olmayan `remaining_capacity` sayısı
      üretilmez ve satış kararında kullanılmaz; hiçbir tablo değiştirilmez.
    """
    if not event or event.get("status") != "published":
        return {
            "show_section": False,
            "can_buy": False,
            "sales_closed": False,
            "remaining_capacity": None,
            "quota_verified": False,
            "notice": None,
        }

    sales_closed = False
    start = _parse_form_datetime(event.get("start_time"))
    if start is not None:
        istanbul_tz = timezone(timedelta(hours=3))
        start_local = (
            start.replace(tzinfo=istanbul_tz)
            if start.tzinfo is None or start.utcoffset() is None
            else start.astimezone(istanbul_tz)
        )
        current_time = now if now is not None else datetime.now(istanbul_tz)
        current_local = (
            current_time.replace(tzinfo=istanbul_tz)
            if current_time.tzinfo is None or current_time.utcoffset() is None
            else current_time.astimezone(istanbul_tz)
        )
        if start_local < current_local + timedelta(minutes=60):
            sales_closed = True

    if sales_closed:
        can_buy = False
        notice = "Bilet satışı etkinlik başlangıcından 1 saat önce kapanmıştır."
    else:
        can_buy = True
        notice = None

    return {
        "show_section": True,
        "can_buy": can_buy,
        "sales_closed": sales_closed,
        "remaining_capacity": None,
        "quota_verified": False,
        "notice": notice,
    }
