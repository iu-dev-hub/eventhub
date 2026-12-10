"""BR-2.7: Cancellation security, persistence, and legacy-schema tests."""

import sqlite3
from pathlib import Path

import pytest

from app.events.cancellation import cancel_event
from app.events.services import EventPermissionError, get_event


@pytest.fixture(params=[False, True], ids=["legacy-schema", "cancel-enabled-schema"])
def cancellation_db(request):
    schema = (Path(__file__).resolve().parents[2] / "app/core/schema.sql").read_text(
        encoding="utf-8"
    )
    new_check = "CHECK (status IN ('draft', 'published', 'cancelled'))"
    assert new_check in schema, "Expected cancelled-enabled Events schema."
    if not request.param:
        schema = schema.replace(new_check, "CHECK (status IN ('draft', 'published'))", 1)
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(schema)
    db.execute(
        "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
        "VALUES (1, 'approved@example.com', 'hash', 'organizer', 1), "
        "(2, 'other@example.com', 'hash', 'organizer', 1), "
        "(3, 'unapproved@example.com', 'hash', 'organizer', 0)"
    )
    db.execute("INSERT INTO venues (id, name, address, capacity) VALUES (1, 'V', 'A', 100)")
    db.execute(
        "INSERT INTO events (id, title, category, venue_id, start_time, "
        "end_time, capacity, price, status, organizer_id) "
        "VALUES (1, 'E', 'C', 1, '2027-02-10T10:00', '2027-02-10T12:00', "
        "50, 10, 'published', 1), "
        "(2, 'Draft', 'C', 1, '2027-02-11T10:00', '2027-02-11T12:00', "
        "50, 0, 'draft', 1)"
    )
    db.execute(
        "INSERT INTO tickets (id, event_id, user_id, status, created_at) "
        "VALUES (7, 1, 2, 'paid', '2026-12-08T10:00:00')"
    )
    db.commit()
    yield db, request.param
    db.close()


def test_cancel_preserves_paid_ticket(cancellation_db):
    db, schema_supports_cancel = cancellation_db
    ok, event, errors = cancel_event(db, 1, 1)
    if schema_supports_cancel:
        assert (ok, errors) == (True, [])
        assert event["status"] == "cancelled"
        assert get_event(db, 1)["status"] == "cancelled"
    else:
        assert ok is False and event is None
        assert "şema" in errors[0].lower()
        assert get_event(db, 1)["status"] == "published"
    assert db.execute("SELECT status FROM tickets WHERE id = 7").fetchone()[0] == "paid"


def test_owner_only(cancellation_db):
    db, _ = cancellation_db
    with pytest.raises(EventPermissionError):
        cancel_event(db, 1, 2)
    assert get_event(db, 1)["status"] == "published"


def test_unapproved_rejected(cancellation_db):
    db, _ = cancellation_db
    with pytest.raises(EventPermissionError):
        cancel_event(db, 1, 3)
    assert get_event(db, 1)["status"] == "published"


def test_draft_cannot_be_cancelled(cancellation_db):
    db, _ = cancellation_db
    assert cancel_event(db, 2, 1) == (
        False,
        None,
        ["Yalnızca yayınlanmış etkinlikler iptal edilebilir."],
    )


@pytest.mark.parametrize("invalid_id", [0, -1, None, True, "1"])
def test_invalid_id(cancellation_db, invalid_id):
    db, _ = cancellation_db
    assert cancel_event(db, invalid_id, 1) == (False, None, ["Geçersiz etkinlik kimliği."])


def test_missing_event(cancellation_db):
    db, _ = cancellation_db
    assert cancel_event(db, 99999, 1) == (False, None, ["Etkinlik bulunamadı."])


def test_repeat_cancel(cancellation_db):
    db, schema_supports_cancel = cancellation_db
    if not schema_supports_cancel:
        pytest.skip("Legacy schema cannot store cancelled status")
    ok, _, _ = cancel_event(db, 1, 1)
    assert ok
    assert cancel_event(db, 1, 1) == (False, None, ["Etkinlik zaten iptal edilmiş."])
