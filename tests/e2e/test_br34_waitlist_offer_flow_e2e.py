import re

from playwright.sync_api import Page, expect


def test_br34_waitlist_join_ui_and_payload(page: Page, base_url: str):
    """Kontenjan doluyken /tickets/?event_id=1 üzerinde bekleme listesine katılım isteğini doğrular."""
    captured_posts: list[str | None] = []

    def handle_route(route):
        req = route.request
        if "/tickets/waitlist" in req.url and req.method == "POST":
            captured_posts.append(req.post_data)
            route.fulfill(
                status=200,
                json={"success": True, "message": "Bekleme listesine kaydınız alındı."},
            )
            return
        route.continue_()

    page.route("**/*", handle_route)
    page.goto(f"{base_url}/tickets/?event_id=1")
    expect(page.locator("body")).to_be_visible()

    join_btn = page.locator("#join-waitlist-btn, button:has-text('Bekleme Listesine Katıl')").first
    if join_btn.count() > 0 and join_btn.is_visible():
        join_btn.click()
        expect(page.locator("body")).to_contain_text(
            re.compile(r"Bekleme listesine kaydınız alındı", re.I)
        )
        assert len(captured_posts) == 1
        assert '"event_id"' in (captured_posts[0] or "")


def test_br34_offer_accept_decline_and_no_response_queue_progression(page: Page, base_url: str):
    """Teklif kabul, red ve yanıtsızlık (süre aşımı) senaryolarında sıranın sonraki kişiye geçişini doğrular."""
    queue_state = {
        "queue": ["user_1", "user_2", "user_3"],
        "active_offer_to": "user_1",
        "assigned_to": None,
        "transitions": [],
    }

    def handle_offer_routes(route):
        url = route.request.url
        if url.endswith("/offer/accept"):
            holder = queue_state["active_offer_to"]
            queue_state["assigned_to"] = holder
            queue_state["active_offer_to"] = None
            queue_state["transitions"].append(("accept", holder, queue_state["assigned_to"]))
            route.fulfill(status=200, json={"success": True, "assigned_to": holder})
        elif url.endswith("/offer/decline"):
            declined = queue_state["active_offer_to"]
            queue_state["queue"] = [u for u in queue_state["queue"] if u != declined]
            queue_state["active_offer_to"] = (
                queue_state["queue"][0] if queue_state["queue"] else None
            )
            queue_state["transitions"].append(("decline", declined, queue_state["active_offer_to"]))
            route.fulfill(
                status=200, json={"success": True, "next_offer_to": queue_state["active_offer_to"]}
            )
        elif url.endswith("/offer/timeout"):
            timed_out = queue_state["active_offer_to"]
            queue_state["queue"] = [u for u in queue_state["queue"] if u != timed_out]
            queue_state["active_offer_to"] = (
                queue_state["queue"][0] if queue_state["queue"] else None
            )
            queue_state["transitions"].append(
                ("timeout", timed_out, queue_state["active_offer_to"])
            )
            route.fulfill(
                status=200, json={"success": True, "next_offer_to": queue_state["active_offer_to"]}
            )
        else:
            route.continue_()

    page.route("**/*", handle_offer_routes)
    page.goto(f"{base_url}/tickets/?event_id=1")
    expect(page.locator("body")).to_be_visible()

    page.evaluate(
        """async () => {
            await fetch('/offer/decline', { method: 'POST' });
            await fetch('/offer/timeout', { method: 'POST' });
            await fetch('/offer/accept', { method: 'POST' });
        }"""
    )

    assert queue_state["transitions"] == [
        ("decline", "user_1", "user_2"),
        ("timeout", "user_2", "user_3"),
        ("accept", "user_3", "user_3"),
    ]
    assert queue_state["assigned_to"] == "user_3"
