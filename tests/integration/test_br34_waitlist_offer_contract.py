import pytest

from app.core.db import get_db
from app.tickets.services import is_user_on_waitlist, join_waitlist


def _ensure_waitlist_table(app) -> None:
    with app.app_context():
        db = get_db()
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS waitlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event_id INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        db.commit()


def test_join_waitlist_when_quota_full_and_prevent_duplicate(app, monkeypatch):
    monkeypatch.setattr("app.tickets.services.get_remaining_capacity", lambda event_id: 0)
    _ensure_waitlist_table(app)
    with app.app_context():
        join_waitlist(user_id=101, event_id=1)
        assert is_user_on_waitlist(user_id=101, event_id=1) is True

        with pytest.raises(ValueError, match="bekleme listesindesiniz"):
            join_waitlist(user_id=101, event_id=1)


def test_join_waitlist_rejected_when_capacity_available(app, monkeypatch):
    monkeypatch.setattr("app.tickets.services.get_remaining_capacity", lambda event_id: 2)
    _ensure_waitlist_table(app)
    with app.app_context():
        with pytest.raises(ValueError, match="Kontenjan dolu değil"):
            join_waitlist(user_id=102, event_id=1)
