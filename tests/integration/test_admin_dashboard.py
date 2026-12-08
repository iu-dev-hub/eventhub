"""BR-1.1 / TG-219: Dashboard yönetici menüsü rol izolasyonu."""

import pytest

from app.accounts.services import register_user


@pytest.mark.parametrize("database_role", ["admin", "participant", "organizer"])
@pytest.mark.parametrize("session_role", ["admin", "participant", "organizer"])
def test_dashboard_admin_menu_uses_current_database_role(app, client, database_role, session_role):
    with app.app_context():
        user = register_user("menu@example.com", "Password123", role=database_role)
    with client.session_transaction() as session:
        session["user_id"] = user["id"]
        session["user_role"] = session_role

    response = client.get("/accounts/dashboard", headers={"Accept": "text/html"})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert ('href="/accounts/admin/organizers"' in html) == (database_role == "admin")
    assert ("Organizatör Onayları" in html) == (database_role == "admin")


def test_admin_follows_dashboard_link_to_organizer_approvals(app, client):
    with app.app_context():
        register_user("menu-admin@example.com", "Password123", role="admin")
    assert (
        client.post(
            "/accounts/login", json={"email": "menu-admin@example.com", "password": "Password123"}
        ).status_code
        == 200
    )
    html = client.get("/accounts/dashboard").get_data(as_text=True)
    assert 'href="/accounts/admin/organizers"' in html
    assert client.get("/accounts/admin/organizers").status_code == 200
