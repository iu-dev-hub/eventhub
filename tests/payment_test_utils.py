from app.core.db import get_db


def seed_payment_data():
    db = get_db()

    db.execute(
        "INSERT OR IGNORE INTO users "
        "(id, email, password_hash, role) "
        "VALUES (7, 'payment-test@example.com', 'test-hash', 'organizer')"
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
