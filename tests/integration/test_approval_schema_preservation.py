"""BR-1.5 / TG-220: Mevcut 0/1 onay sözleşmesi ve ilişkili veriler korunur."""

from app.accounts.services import ensure_user_columns
from app.core.db import get_db, init_db


def test_reinitialization_preserves_mixed_approvals_schema_and_related_records(app):
    with app.app_context():
        db = get_db()
        db.executemany(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, 'existing-hash', 'organizer', ?)",
            [(1, "approved@example.com", 1), (2, "pending@example.com", 0)],
        )
        db.execute("INSERT INTO venues VALUES (1, 'Salon', 'Adres', 100)")
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, status, organizer_id) VALUES "
            "(1, 'Yayımlanmış etkinlik', 'Konser', 1, '2027-01-01T10:00', "
            "'2027-01-01T12:00', 50, 'published', 1)"
        )
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
            "VALUES (1, 1, 2, 'paid', '2026-12-01T10:00')"
        )
        db.commit()
        schema = [
            tuple(row)
            for row in db.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
        ]
        tables = ("users", "venues", "events", "tickets")
        before = {
            table: [tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY id")]
            for table in tables
        }

        for _ in range(2):
            init_db()
            ensure_user_columns(db)

        assert [
            tuple(row)
            for row in db.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
        ] == schema
        for table in tables:
            assert [
                tuple(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY id")
            ] == before[table]
        columns = {row["name"]: row for row in db.execute("PRAGMA table_info(users)")}
        assert "rejected" not in columns
        approval = columns["organizer_approved"]
        assert (approval["type"], approval["notnull"], approval["dflt_value"]) == (
            "BOOLEAN",
            1,
            "0",
        )
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
