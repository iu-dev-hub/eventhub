"""BR-1.5 / TG-224: Açık oturum onay değişikliklerini Events'te anında izler.

TG-222'nin POST akışı yerine harici değişiklik test DB'sinde simüle edilir.
JSON yayımlama reddi 403'tür; HTML reddi ise hata mesajıyla 302 yönlendirir.
HTML davranışının doğrulanması, kabul kriterindeki 403 eksikliğini gidermez.
"""

import pytest

from app.accounts.services import is_approved_organizer, register_user
from app.core.db import get_db
from app.events import services


@pytest.mark.parametrize(
    "accept", ["text/html", "application/json"], ids=["html-302-existing-behavior", "json-403"]
)
def test_events_deny_revoked_organizer_and_restore_access(app, client, accept):
    with app.app_context():
        user = register_user("events-owner@example.com", "Password123", role="organizer")
        db = get_db()
        db.execute("UPDATE users SET organizer_approved=1 WHERE id=?", (user["id"],))
        db.execute("INSERT INTO venues VALUES (1, 'Salon', 'Adres', 100)")
        db.executemany(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, status, organizer_id) VALUES (?, ?, 'Konser', 1, ?, ?, 50, ?, ?)",
            [
                (
                    1,
                    "Mevcut yayın",
                    "2027-01-01T10:00",
                    "2027-01-01T12:00",
                    "published",
                    user["id"],
                ),
                (2, "Bekleyen taslak", "2027-01-02T10:00", "2027-01-02T12:00", "draft", user["id"]),
            ],
        )
        db.commit()
        published = dict(db.execute("SELECT * FROM events WHERE id=1").fetchone())
        draft = dict(db.execute("SELECT * FROM events WHERE id=2").fetchone())
    assert (
        client.post(
            "/accounts/login", json={"email": user["email"], "password": "Password123"}
        ).status_code
        == 200
    )
    assert client.get("/events/create").status_code == 200

    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET organizer_approved=0 WHERE id=?", (user["id"],))
        db.commit()
        assert is_approved_organizer(user["id"], db) is False
        assert services.is_approved_organizer(user["id"], db) is False
        with pytest.raises(services.EventPermissionError):
            services.create_draft_event(
                db,
                user["id"],
                "Yeni",
                "Konser",
                "Salon",
                "2027-01-03T10:00",
                "2027-01-03T12:00",
                50,
                0,
            )
        with pytest.raises(services.EventPermissionError):
            services.publish_event(db, 2, user["id"])

    headers = {"Accept": accept}
    form = {
        "title": "Yeni taslak",
        "category": "Konser",
        "venue_id": "1",
        "start_time": "2027-01-03T10:00",
        "end_time": "2027-01-03T12:00",
        "capacity": "50",
        "price": "0",
    }
    assert client.get("/events/create", headers=headers).status_code == 403
    assert client.post("/events/create", data=form, headers=headers).status_code == 403
    denied = client.post("/events/2/publish", headers=headers)
    permission_message = (
        "Etkinliği yayınlamak için yönetici onaylı etkinlik sahibi organizatör olmalısınız."
    )
    if accept == "application/json":
        assert denied.status_code == 403
        assert denied.is_json
        assert denied.get_json()["error"] == permission_message
    else:
        # Mevcut HTML sözleşmesini belgeleyelim; 403 kabul kriteri hâlâ karşılanmıyor.
        assert denied.status_code == 302
        assert denied.headers["Location"] == "/events/"
        landing = client.get(denied.headers["Location"], headers=headers)
        assert landing.status_code == 200
        assert landing.mimetype == "text/html"
        alert = f'<p class="message error" role="alert">{permission_message}</p>'
        assert alert in landing.get_data(as_text=True)
    assert app.test_client().get("/events/1", headers=headers).status_code == 200
    with app.app_context():
        db = get_db()
        assert dict(db.execute("SELECT * FROM events WHERE id=1").fetchone()) == published
        assert dict(db.execute("SELECT * FROM events WHERE id=2").fetchone()) == draft
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
        db.execute("UPDATE users SET organizer_approved=1 WHERE id=?", (user["id"],))
        db.commit()
        assert is_approved_organizer(user["id"], db) is True

    assert client.get("/events/create", headers=headers).status_code == 200
    assert client.post("/events/create", data=form, headers=headers).status_code == 302
    assert client.post("/events/2/publish", headers=headers).status_code == (
        302 if accept == "text/html" else 200
    )
    with app.app_context():
        db = get_db()
        assert db.execute("SELECT status FROM events WHERE id=2").fetchone()[0] == "published"
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 3
        assert dict(db.execute("SELECT * FROM events WHERE id=1").fetchone()) == published
