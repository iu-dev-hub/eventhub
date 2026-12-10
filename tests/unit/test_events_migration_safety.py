"""BR-2.7: Beklenmeyen Events nesnelerinde güvenli migration reddi."""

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


def _events_table_sql(db):
    return db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'events'"
    ).fetchone()["sql"]


def _assert_legacy_schema_intact(db):
    """Reddedilen migration mevcut şemaya dokunmamalı."""
    assert "'cancelled'" not in _events_table_sql(db).lower()
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.in_transaction is False


def test_unexpected_event_index_blocks_migration_without_data_loss(app):
    with app.app_context():
        db = get_db()
        _make_events_legacy(db)
        db.execute("CREATE INDEX idx_events_extra_title ON events(title)")
        db.commit()

        with pytest.raises(RuntimeError, match="indeks|tetikleyici"):
            migrate_events_cancelled_status(db)

        names = {
            row["name"]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'events'"
            )
        }
        assert "idx_events_extra_title" in names
        assert "idx_events_status" in names
        assert "idx_events_organizer_id" in names
        _assert_legacy_schema_intact(db)


def test_unexpected_event_trigger_blocks_migration_without_data_loss(app):
    with app.app_context():
        db = get_db()
        _make_events_legacy(db)
        db.execute(
            """CREATE TRIGGER trg_events_protect
            BEFORE DELETE ON events
            BEGIN
                SELECT RAISE(ABORT, 'event deletion blocked');
            END"""
        )
        db.commit()

        with pytest.raises(RuntimeError, match="indeks|tetikleyici"):
            migrate_events_cancelled_status(db)

        trigger = db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name = ?",
            ("trg_events_protect",),
        ).fetchone()
        assert trigger is not None
        _assert_legacy_schema_intact(db)
