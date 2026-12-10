"""BR-1.5 / TG-221: Onay listeleri yalnızca gerekli organizatör alanlarını döndürür."""

from app.accounts.services import list_approved_organizers, list_pending_organizers
from app.core.db import get_db


def test_listing_separates_organizers_and_does_not_commit(app):
    with app.app_context():
        db = get_db()
        assert list_approved_organizers() == []
        assert list_pending_organizers() == []
        db.executemany(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (?, ?, 'private-hash', ?, ?)",
            [
                (1, "approved@example.com", "organizer", 1),
                (2, "pending@example.com", "organizer", 0),
                (3, "admin@example.com", "admin", 1),
                (4, "participant@example.com", "participant", 1),
                (5, "invalid@example.com", "organizer", 2),
            ],
        )
        approved = list_approved_organizers()
        pending = list_pending_organizers()
        assert [user["id"] for user in approved] == [1]
        assert [user["id"] for user in pending] == [2]
        for user in approved + pending:
            assert set(user) == {"id", "first_name", "last_name", "email"}
        assert db.in_transaction
        db.rollback()
        assert list_approved_organizers() == []
        assert list_pending_organizers() == []
