from flask import url_for


def test_ticket_selection_page_url_and_redirects(app, client):
    with app.test_request_context():
        index_url = url_for("tickets.index")
        my_tickets_url = url_for("tickets.my_tickets")

    assert index_url == "/tickets/"
    assert my_tickets_url == "/tickets/my-tickets"

    resp = client.get("/tickets/", follow_redirects=False)
    assert resp.status_code == 200

    unslashed = client.get("/tickets", follow_redirects=False)
    assert unslashed.status_code in (200, 301, 308)

    missing_event_route = client.get("/tickets/999999", follow_redirects=False)
    assert missing_event_route.status_code == 404

    purchase_resp = client.post(
        "/tickets/purchase",
        data={"event_id": "", "user_id": ""},
        follow_redirects=False,
    )
    assert purchase_resp.status_code in (302, 303)
    assert purchase_resp.headers["Location"].endswith("/tickets/")

    waitlist_resp = client.post(
        "/tickets/waitlist",
        data={},
        follow_redirects=False,
    )
    assert waitlist_resp.status_code in (302, 303)
    assert waitlist_resp.headers["Location"].endswith("/tickets/")
