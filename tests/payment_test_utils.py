from app.core.db import get_db


def seed_payment_data():
    """Ödeme ve koltuk kilitleme testleri için örnek kullanıcı, salon ve etkinlik ekler."""
    db = get_db()

    db.execute(
        "INSERT OR IGNORE INTO users "
        "(id, email, password_hash, role) "
        "VALUES (7, 'payment-test@example.com', 'test-hash', 'organizer')"
    )
    db.execute(
        "INSERT OR IGNORE INTO users "
        "(id, email, password_hash, role) "
        "VALUES (8, 'payment-other@example.com', 'test-hash', 'participant')"
    )

    db.execute(
        "INSERT OR IGNORE INTO venues "
        "(id, name, address, capacity) "
        "VALUES (1, 'Test Venue', 'Test Address', 100)"
    )

    db.execute(
        "INSERT OR IGNORE INTO events "
        "(id, title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) "
        "VALUES (1, 'Test Event', 'Test', 1, "
        "'2027-01-01 10:00:00', '2027-01-01 12:00:00', "
        "100, 100, 'published', 7)"
    )

    db.commit()


def login_test_client(
    client,
    user_id=7,
    email="payment-test@example.com",
    role="organizer",
):
    """Test istemcisi için oturum bilgilerini ayarlar."""
    with client.session_transaction() as session:
        session["user_id"] = user_id
        session["user_email"] = email
        session["user_role"] = role
    return client
