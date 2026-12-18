"""SQLite database connection and initialization.

Veritabanını oluşturmak için:
    flask --app app init-db
"""

import sqlite3
from pathlib import Path

import click
from flask import Flask, current_app, g
from flask.cli import with_appcontext

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def get_db() -> sqlite3.Connection:
    """İstek boyunca kullanılacak veritabanı bağlantısını döndürür."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=10.0)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 10000")
    return g.db


def close_db(_error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _tickets_has_event_fk(db: sqlite3.Connection) -> bool:
    """tickets.event_id -> events.id ilişkisi var mı? ('to' boşsa hedef PRIMARY KEY'dir.)"""
    return any(
        r["from"] == "event_id" and r["table"] == "events" and r["to"] in ("id", None)
        for r in db.execute("PRAGMA foreign_key_list(tickets)")
    )


def _migrate_tickets_event_fk(db: sqlite3.Connection) -> None:
    """Eski veritabanlarında tickets.event_id -> events.id FK'sini ekler (TG-117).

    schema.sql'deki CREATE TABLE IF NOT EXISTS mevcut tabloyu değiştirmediğinden, FK'siz
    oluşturulmuş tickets tablosu yeniden kurulur. Var olan biletler korunur. Geçerli bir
    etkinliğe bağlı olmayan (yetim) bilet varsa işlem geri alınır ve RuntimeError fırlatılır.
    Tablo yapısı schema.sql'deki tickets tanımıyla aynı tutulmalıdır.
    """
    if _tickets_has_event_fk(db):
        return
    db.commit()
    db.execute("PRAGMA foreign_keys = OFF")  # işlem dışında olmalı
    try:
        db.execute("BEGIN")
        db.execute(
            """CREATE TABLE tickets_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'reserved',
                qr_code TEXT UNIQUE,
                created_at TEXT NOT NULL,
                FOREIGN KEY (event_id) REFERENCES events(id)
            )"""
        )
        db.execute(
            "INSERT INTO tickets_new (id, event_id, user_id, status, qr_code, created_at) "
            "SELECT id, event_id, user_id, status, qr_code, created_at FROM tickets"
        )
        db.execute("DROP TABLE tickets")
        db.execute("ALTER TABLE tickets_new RENAME TO tickets")
        orphans = db.execute("PRAGMA foreign_key_check(tickets)").fetchall()
        if orphans:
            db.execute("ROLLBACK")
            raise RuntimeError(
                f"tickets tablosunda geçerli bir etkinliğe bağlı olmayan {len(orphans)} kayıt var; "
                "FK eklenemedi. Bu biletleri düzeltin/silin ve init-db'yi tekrar çalıştırın."
            )
        db.execute("COMMIT")
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.execute("PRAGMA foreign_keys = ON")


def _migrate_seat_lock_owner(db: sqlite3.Connection) -> None:
    """Koltuk kilidinin sahibini saklayan alanı eski veritabanlarına ekler."""
    columns = {row["name"] for row in db.execute("PRAGMA table_info(seats)")}
    if "locked_by" not in columns:
        db.execute("ALTER TABLE seats ADD COLUMN locked_by INTEGER REFERENCES users(id)")
        db.commit()


def init_db() -> None:
    """Şemayı oluşturur; mevcut tabloları ve verileri koruyarak günceller."""
    from app.accounts.services import ensure_user_columns
    from app.events.migrations import migrate_events_cancelled_status

    db = get_db()
    db.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    db.commit()

    ensure_user_columns(db)
    db.commit()

    migrate_events_cancelled_status(db)
    _migrate_seat_lock_owner(db)
    _migrate_tickets_event_fk(db)


@click.command("init-db")
@with_appcontext
def init_db_command() -> None:
    init_db()
    click.echo("Database initialized.")


def seed_db() -> dict[str, int]:
    """Örnek veriyi (yönetici, organizatör, öğrenci, kullanıcı, salon, 2 etkinlik) yükler."""
    from datetime import datetime, timedelta, timezone

    from app.accounts.services import register_user

    db = get_db()

    def _ensure_user(
        email: str,
        password: str,
        role: str,
        first_name: str,
        last_name: str,
        *,
        is_student: bool = False,
        student_number: str | None = None,
        organizer_approved: bool = False,
    ) -> int:
        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing is not None:
            user_id = int(existing["id"])
        else:
            created = register_user(
                email=email,
                password=password,
                role=role,
                first_name=first_name,
                last_name=last_name,
                is_student=is_student,
                student_number=student_number,
            )
            user_id = int(created["id"])
        if role == "organizer" and organizer_approved:
            db.execute("UPDATE users SET organizer_approved = 1 WHERE id = ?", (user_id,))
            db.commit()
        return user_id

    admin_id = _ensure_user(
        "admin@eventhub.local",
        "Admin1234",
        "admin",
        "Sistem",
        "Yöneticisi",
    )
    organizer_id = _ensure_user(
        "organizer@eventhub.local",
        "Organizer1234",
        "organizer",
        "Onaylı",
        "Organizatör",
        organizer_approved=True,
    )
    student_id = _ensure_user(
        "student@eventhub.local",
        "Student1234",
        "participant",
        "Öğrenci",
        "Katılımcı",
        is_student=True,
        student_number="20260001",
    )
    user_id = _ensure_user(
        "user@eventhub.local",
        "User1234",
        "participant",
        "Normal",
        "Kullanıcı",
    )

    venue_row = db.execute(
        "SELECT id FROM venues WHERE name = ?", ("Ana Konferans Salonu",)
    ).fetchone()
    if venue_row is not None:
        venue_id = int(venue_row["id"])
    else:
        cur = db.execute(
            "INSERT INTO venues (name, address, capacity) VALUES (?, ?, ?)",
            ("Ana Konferans Salonu", "Beyazıt, İstanbul", 100),
        )
        venue_id = int(cur.lastrowid)

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0, tzinfo=None)
    far_start = (now + timedelta(days=20)).strftime("%Y-%m-%dT%H:%M")
    far_end = (now + timedelta(days=20, hours=2)).strftime("%Y-%m-%dT%H:%M")
    near_start = (now + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
    near_end = (now + timedelta(hours=2, minutes=30)).strftime("%Y-%m-%dT%H:%M")

    def _ensure_event(
        title: str,
        category: str,
        start_time: str,
        end_time: str,
        capacity: int,
        price: float,
    ) -> int:
        row = db.execute("SELECT id FROM events WHERE title = ?", (title,)).fetchone()
        if row is not None:
            return int(row["id"])
        cur = db.execute(
            "INSERT INTO events "
            "(title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'published', ?)",
            (title, category, venue_id, start_time, end_time, capacity, price, organizer_id),
        )
        return int(cur.lastrowid)

    far_event_id = _ensure_event(
        "Erken Kayıt Teknoloji Zirvesi",
        "Teknoloji",
        far_start,
        far_end,
        100,
        200.0,
    )
    near_event_id = _ensure_event(
        "Yaklaşan Açılış Semineri",
        "Seminer",
        near_start,
        near_end,
        50,
        100.0,
    )
    db.commit()

    return {
        "admin_id": admin_id,
        "organizer_id": organizer_id,
        "student_id": student_id,
        "user_id": user_id,
        "venue_id": venue_id,
        "far_event_id": far_event_id,
        "near_event_id": near_event_id,
    }


@click.command("seed-db")
@with_appcontext
def seed_db_command() -> None:
    """Boş veritabanına örnek veri yükler."""
    seed_db()
    click.echo("Sample data seeded.")


def init_app(app: Flask) -> None:
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    app.cli.add_command(seed_db_command)
