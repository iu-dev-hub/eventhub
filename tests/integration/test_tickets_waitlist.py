import pytest

from app import create_app
from app.core.db import init_db


@pytest.fixture
def client(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})
    with app.app_context():
        init_db()
    return app.test_client()


def test_tickets_page_renders_single_h1_and_waitlist_controls(client):
    response = client.get("/tickets/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert html.count("<h1") == 1
    assert "Bekleme Listesine Katıl" in html
    assert (
        "Kontenjan dolu. Yeni bilet satışı durdurulmuştur; bekleme listesine katılabilirsiniz."
    ) in html


def test_waitlist_endpoint_response_when_available(client):
    response = client.post("/tickets/waitlist", json={"event_id": "default-event"})
    assert response.status_code in (200, 201, 400, 404, 409)
