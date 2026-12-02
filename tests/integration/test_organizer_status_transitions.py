"""BR-1.5 / TG-223: Onayın kaldırılması ve geri verilmesi açık oturuma yansır.

Harici onay değişikliği doğrudan geçici test DB'sinde simüle edilir.
TG-222'nin henüz main'de olmayan POST işlemi bu teste kopyalanmaz.
"""

import pytest

from app.accounts.services import register_user
from app.core.db import get_db


@pytest.mark.parametrize("page", ["profile", "dashboard"])
def test_open_session_refreshes_after_revocation_and_reapproval(app, client, page):
    with app.app_context():
        user = register_user(
            "status@example.com", "Password123", role="organizer", first_name="Deniz"
        )
        db = get_db()
        original = dict(db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone())
    assert (
        client.post(
            "/accounts/login", json={"email": user["email"], "password": "Password123"}
        ).status_code
        == 200
    )
    with client.session_transaction() as session:
        session["organizer_approved"] = True

    for approval, expected, absent in [
        (1, "Onaylandı", "Onay Bekliyor"),
        (0, "Onay Bekliyor", "Onaylandı"),
        (1, "Onaylandı", "Onay Bekliyor"),
    ]:
        with app.app_context():
            db = get_db()
            db.execute("UPDATE users SET organizer_approved=? WHERE id=?", (approval, user["id"]))
            db.commit()
        response = client.get(f"/accounts/{page}", headers={"Accept": "text/html"})
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert f"<strong>{expected}</strong>" in html
        assert f"<strong>{absent}</strong>" not in html
        assert "Deniz" in html
        with client.session_transaction() as session:
            assert session["user_id"] == user["id"]
            assert session["user_role"] == "organizer"
            assert session["organizer_approved"] is True
        with app.app_context():
            current = dict(
                get_db().execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
            )
            assert current == {**original, "organizer_approved": approval}
