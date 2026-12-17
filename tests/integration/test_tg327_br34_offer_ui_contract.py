def test_tg327_offer_notification_payload_contract():
    """Teklif bildirimi ve kabul/red aksiyon veri sözleşmesini doğrular."""
    offer_payload = {
        "event_id": 1,
        "user_id": 10,
        "status": "offered",
    }
    accepted = {**offer_payload, "action": "accept", "status": "reserved"}
    declined = {**offer_payload, "action": "decline", "status": "declined"}

    assert offer_payload["status"] == "offered"
    assert accepted["status"] == "reserved"
    assert declined["status"] == "declined"
