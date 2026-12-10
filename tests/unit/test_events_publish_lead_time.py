
"""TG-306 / BR-2.5: Etkinlik yayınlama için en az 60 dakika koşulu."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.db import get_db
from app.events import services

ISTANBUL = timezone(timedelta(hours=3))
FIXED_NOW = datetime(2026, 12, 10, 12, 0, tzinfo=ISTANBUL)


@pytest.fixture
def publish_db(app):
    with app.app_context():
        db = get_db()

        columns = {
            r["name"]
            for r in db.execute("PRAGMA table_info(users)")
        }

        if "organizer_approved" not in columns:
            db.execute(
                "ALTER TABLE users ADD COLUMN organizer_approved "
                "INTEGER NOT NULL DEFAULT 0"
            )

        db.execute(
            "INSERT INTO users "
            "(id, email, password_hash, role, organizer_approved) "
            "VALUES (1, 'tg306@example.com', 'x', 'organizer', 1)"
        )

        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (1, 'TG306 Salonu', 'Test adresi', 40)"
        )

        db.commit()
        yield db


def _insert_draft(db, minutes_until_start):
    """Test için başlangıç zamanına göre taslak etkinlik oluşturur."""

    start = FIXED_NOW + timedelta(minutes=minutes_until_start)
    end = start + timedelta(hours=2)

    cursor = db.execute(
        "INSERT INTO events "
        "(title, category, venue_id, start_time, end_time, "
        "capacity, price, status, organizer_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "TG306 Etkinliği",
            "Eğitim",
            1,
            start.strftime("%Y-%m-%dT%H:%M:%S"),
            end.strftime("%Y-%m-%dT%H:%M:%S"),
            20,
            0,
            "draft",
            1,
        ),
    )

    db.commit()
    return cursor.lastrowid


@pytest.mark.parametrize(
    "minutes_until_start,allowed",
    [
        (61, True),
        (60, True),
        (59, False),
        (0, False),
        (-5, False),
    ],
)
def test_publish_boundary_values(
    publish_db, minutes_until_start, allowed
):
    """BR-2.5: Yayınlama için 60 dakika sınırını doğrular."""

    event_id = _insert_draft(
        publish_db, minutes_until_start
    )

    event = services.get_event(publish_db, event_id)

    errors = services._validate_event_for_publishing(
        publish_db,
        event,
        now=FIXED_NOW,
    )

    assert (not errors) is allowed

    if not allowed:
        assert any(
            "en az 1 saat" in error
            for error in errors
        )

    # Doğrulama veritabanı durumunu değiştirmemelidir.
    assert (
        services.get_event(publish_db, event_id)["status"]
        == "draft"
    )


def test_exact_second_before_boundary_is_rejected(publish_db):
    """59 dakika 59 saniye kalan etkinlik yayınlanamaz."""

    event_id = _insert_draft(publish_db, 60)

    event = services.get_event(publish_db, event_id)

    errors = services._validate_event_for_publishing(
        publish_db,
        event,
        now=FIXED_NOW + timedelta(seconds=1),
    )

    assert any(
        "en az 1 saat" in error
        for error in errors
    )


def test_aware_utc_start_converted_to_turkey_time(publish_db):
    """UTC tarihleri Türkiye saatine çevrilerek doğrulanır."""

    event_id = _insert_draft(publish_db, 60)

    # Türkiye saati 13:00 -> UTC 10:00
    db_start = (
        FIXED_NOW + timedelta(hours=1)
    ).astimezone(timezone.utc)

    # Başlangıç ve bitiş aynı saat diliminde tutulur.
    db_end = db_start + timedelta(hours=2)

    publish_db.execute(
        """
        UPDATE events
        SET start_time = ?, end_time = ?
        WHERE id = ?
        """,
        (
            db_start.isoformat(),
            db_end.isoformat(),
            event_id,
        ),
    )

    publish_db.commit()

    event = services.get_event(publish_db, event_id)

    errors = services._validate_event_for_publishing(
        publish_db,
        event,
        now=FIXED_NOW,
    )

    assert errors == []
