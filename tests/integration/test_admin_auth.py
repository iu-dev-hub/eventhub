"""BR-1.1 / TG-218: Yönetici girişi ve güncel rol denetimi."""

import pytest

from app.accounts.services import register_user
from app.core.db import get_db


@pytest.fixture
def admin_session(app, client):
    with app.app_context():
        admin = register_user("trusted-admin@example.com", "Password123", role="admin")
    response = client.post(
        "/accounts/login",
        json={"email": admin["email"], "password": "Password123"},
    )
    assert response.status_code == 200
    return client, admin["id"]


def test_admin_login_opens_both_admin_endpoints(admin_session):
    client, _ = admin_session
    for path in ("/accounts/admin/status", "/accounts/admin/organizers"):
        assert client.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/accounts/admin/status", "/accounts/admin/organizers"])
@pytest.mark.parametrize("current_role", ["participant", "organizer"])
def test_admin_session_cannot_outlive_database_role(app, admin_session, path, current_role):
    client, admin_id = admin_session
    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET role=? WHERE id=?", (current_role, admin_id))
        db.commit()
    assert client.get(path).status_code == 403


@pytest.mark.parametrize("path", ["/accounts/admin/status", "/accounts/admin/organizers"])
def test_removed_admin_session_is_rejected_and_cleared(app, admin_session, path):
    client, admin_id = admin_session
    with app.app_context():
        db = get_db()
        db.execute("DELETE FROM users WHERE id=?", (admin_id,))
        db.commit()
    assert client.get(path).status_code == 401
    with client.session_transaction() as session:
        assert "user_id" not in session
