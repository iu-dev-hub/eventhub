"""BR-2.7: isolated, rollback-safe status schema upgrade tests."""

import pytest

from app.core.db import get_db
from app.events.migrations import migrate_events_cancelled_status


def _make_events_legacy(db):
    """Rebuild events with the old CHECK only inside a pytest temporary database."""
    ddl = db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='events'"
    ).fetchone()[0]
    assert "CHECK (status IN ('draft', 'published', 'cancelled'))" in ddl
    db.commit()
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        db.execute("BEGIN IMMEDIATE")
        legacy_ddl = ddl.replace(
            "CHECK (status IN ('draft', 'published', 'cancelled'))",
            "CHECK (status IN ('draft', 'published'))",
            1,
        ).replace("CREATE TABLE events", "CREATE TABLE events_legacy", 1)
        db.execute(legacy_ddl)
        db.execute("INSERT INTO events_legacy SELECT * FROM events")
        db.execute("DROP TABLE events")
        db.execute("ALTER TABLE events_legacy RENAME TO events")
        db.execute("CREATE INDEX idx_events_organizer_id ON events(organizer_id)")
        db.execute("CREATE INDEX idx_events_status ON events(status)")
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    finally:
        db.execute("PRAGMA foreign_keys = ON")


@pytest.fixture
def event_db(app):
    with app.app_context():
        db = get_db()
        _make_events_legacy(db)
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (1, 'migration@example.com', 'x', 'organizer', 1)"
        )
        db.execute("INSERT INTO venues (id, name, address, capacity) VALUES (1, 'A', 'B', 50)")
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, "
            "end_time, capacity, price, status, organizer_id) VALUES "
            "(7, 'E', 'C', 1, '2027-01-01T10:00', '2027-01-01T12:00', "
            "50, 0, 'published', 1)"
        )
        db.execute(
            "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
            "VALUES (10, 7, 1, 'paid', '2026-12-08T10:00')"
        )
        db.commit()
        yield db


def test_migration_preserves_records_and_fk(event_db):
    assert migrate_events_cancelled_status(event_db) is True
    assert event_db.execute("SELECT status FROM events WHERE id=7").fetchone()[0] == "published"
    assert event_db.execute("SELECT event_id FROM tickets WHERE id=10").fetchone()[0] == 7
    assert event_db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert event_db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    event_db.execute("UPDATE events SET status='cancelled' WHERE id=7")
    event_db.commit()
    assert event_db.execute("SELECT status FROM events WHERE id=7").fetchone()[0] == "cancelled"


def test_migration_is_idempotent(event_db):
    assert migrate_events_cancelled_status(event_db) is True
    assert migrate_events_cancelled_status(event_db) is False


def test_migration_rejects_open_transaction(event_db):
    event_db.execute("INSERT INTO venues (name, address, capacity) VALUES ('B', 'B', 20)")
    with pytest.raises(RuntimeError, match="açık işlem"):
        migrate_events_cancelled_status(event_db)
    event_db.rollback()
    assert event_db.execute("SELECT name FROM venues WHERE name='B'").fetchone() is None


def test_old_schema_remains_before_migration(event_db):
    with pytest.raises(Exception, match="CHECK constraint"):
        event_db.execute("UPDATE events SET status='cancelled' WHERE id=7")
    event_db.rollback()
    assert event_db.execute("SELECT status FROM events WHERE id=7").fetchone()[0] == "published"
