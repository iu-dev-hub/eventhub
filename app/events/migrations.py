"""Events-owned schema upgrade for BR-2.7 (explicit invocation only).

Never invokes itself on import. Existing data is preserved or transaction rolls back.
"""

import sqlite3

EXPECTED_COLUMNS = (
    "id",
    "title",
    "category",
    "venue_id",
    "start_time",
    "end_time",
    "capacity",
    "price",
    "status",
    "organizer_id",
)


def migrate_events_cancelled_status(db: sqlite3.Connection) -> bool:
    """Allow events.status='cancelled' without changing event IDs or related rows.

    Returns True if migrated, False if already supported. Run on a backed-up DB.
    Refuses to rebuild a table with unexpected columns or other inbound FKs.
    """
    if db.in_transaction:
        raise RuntimeError("Migration öncesinde açık işlem olmamalıdır.")

    columns = tuple(row["name"] for row in db.execute("PRAGMA table_info(events)"))
    if columns != EXPECTED_COLUMNS:
        raise RuntimeError("Events tablo yapısı beklenenden farklı; migration durduruldu.")

    schema_row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'events'"
    ).fetchone()
    if schema_row is None:
        raise RuntimeError("events tablosu bulunamadı.")

    # SQLite has no ALTER COLUMN CHECK. Detect support with table SQL (not PRAGMA
    # ignore_check_constraints, which would bypass protection).
    ddl = schema_row[0].lower()
    if "'cancelled'" in ddl:
        return False
    if "'draft', 'published'" not in ddl:
        raise RuntimeError("Bilinmeyen Events durum kısıtı; migration durduruldu.")

    # Refuse to drop any unexpected indexes or triggers during the table rebuild.
    objects = db.execute(
        """
        SELECT type, name, sql
        FROM sqlite_master
        WHERE tbl_name = 'events'
          AND type IN ('index', 'trigger')
        """
    ).fetchall()
    expected_indexes = {
        "idx_events_organizer_id": ("CREATE INDEX idx_events_organizer_id ON events(organizer_id)"),
        "idx_events_status": ("CREATE INDEX idx_events_status ON events(status)"),
    }
    actual_indexes = {row["name"]: row["sql"] for row in objects if row["type"] == "index"}
    has_triggers = any(row["type"] == "trigger" for row in objects)
    if has_triggers or actual_indexes != expected_indexes:
        raise RuntimeError(
            "Events tablosunda beklenmeyen indeks veya tetikleyici bulundu; migration durduruldu."
        )

    # All foreign keys referring to events are preserved by keeping table name/IDs.
    # Check entire database before and after; pre-existing violations abort migration.
    violations = db.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(
            "Veritabanında önceden yabancı anahtar ihlali var; migration durduruldu."
        )

    fk_enabled = bool(db.execute("PRAGMA foreign_keys").fetchone()[0])
    if not fk_enabled:
        raise RuntimeError("Migration için PRAGMA foreign_keys=ON gerekli.")

    # SQLite table rebuild requires FK enforcement off OUTSIDE transaction. There
    # must be no concurrent writers while invoking this maintenance operation.
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE events_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                venue_id INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                capacity INTEGER NOT NULL CHECK (capacity > 0),
                price REAL NOT NULL DEFAULT 0 CHECK (price >= 0),
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'published', 'cancelled')),
                organizer_id INTEGER NOT NULL,
                FOREIGN KEY (venue_id) REFERENCES venues(id),
                FOREIGN KEY (organizer_id) REFERENCES users(id)
            )"""
        )
        db.execute(
            """INSERT INTO events_new
                (id, title, category, venue_id, start_time, end_time,
                 capacity, price, status, organizer_id)
                SELECT id, title, category, venue_id, start_time, end_time,
                       capacity, price, status, organizer_id FROM events"""
        )
        db.execute("DROP TABLE events")
        db.execute("ALTER TABLE events_new RENAME TO events")
        db.execute("CREATE INDEX idx_events_organizer_id ON events(organizer_id)")
        db.execute("CREATE INDEX idx_events_status ON events(status)")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Migration sonrası FK ihlali; işlem geri alındı.")
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys = ON")
    return True
