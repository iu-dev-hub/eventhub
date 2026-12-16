"""Taslak etkinlik düzenleme (update_draft_event) birim testleri (BR-1.5, BR-2.2–2.4)."""

import pytest

from app.core.db import get_db
from app.events import services


@pytest.fixture
def draft_edit_db(app):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) VALUES "
            "(1, 'owner_de@example.com', 'x', 'organizer', 1), "
            "(2, 'other_de@example.com', 'x', 'organizer', 1), "
            "(3, 'pending_de@example.com', 'x', 'organizer', 0), "
            "(4, 'admin_de@example.com', 'x', 'admin', 0)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) VALUES "
            "(1, 'Salon 1', 'Adres 1', 100), "
            "(2, 'Salon 2', 'Adres 2', 50)"
        )
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) VALUES "
            "(10, 'İlk Taslak', 'Eğitim', 1, '2027-04-10T10:00', '2027-04-10T12:00', "
            "60, 100, 'draft', 1), "
            "(11, 'Yayındaki Etkinlik', 'Konferans', 1, '2027-04-10T14:00', '2027-04-10T16:00', "
            "80, 150, 'published', 1), "
            "(12, 'İptal Etkinlik', 'Konser', 1, '2027-04-11T10:00', '2027-04-11T12:00', "
            "50, 50, 'cancelled', 1)"
        )
        db.commit()
        yield db


def test_owner_can_update_own_draft_including_free_price(draft_edit_db):
    ok, event, errors = services.update_draft_event(
        draft_edit_db,
        10,
        1,
        "Güncellenmiş Taslak",
        "Konferans",
        "2027-04-10T12:00",
        "2027-04-10T14:00",
        50,
        0,
        venue_id=2,
    )

    assert ok is True
    assert errors == []
    assert event["title"] == "Güncellenmiş Taslak"
    assert event["category"] == "Konferans"
    assert event["venue_id"] == 2
    assert event["capacity"] == 50
    assert event["price"] == 0.0
    assert event["status"] == "draft"


def test_other_organizer_cannot_update_draft(draft_edit_db):
    with pytest.raises(services.EventPermissionError):
        services.update_draft_event(
            draft_edit_db,
            10,
            2,
            "Hack",
            "Eğitim",
            "2027-04-10T10:00",
            "2027-04-10T12:00",
            40,
            10,
            venue_id=1,
        )
    assert services.get_event(draft_edit_db, 10)["title"] == "İlk Taslak"


def test_unapproved_organizer_and_admin_cannot_update_draft(draft_edit_db):
    for bad_user in (3, 4):
        with pytest.raises(services.EventPermissionError):
            services.update_draft_event(
                draft_edit_db,
                10,
                bad_user,
                "Hack",
                "Eğitim",
                "2027-04-10T10:00",
                "2027-04-10T12:00",
                40,
                10,
                venue_id=1,
            )


def test_published_and_cancelled_events_cannot_be_edited(draft_edit_db):
    ok_pub, ev_pub, err_pub = services.update_draft_event(
        draft_edit_db,
        11,
        1,
        "Değişmemeli",
        "Konferans",
        "2027-04-10T14:00",
        "2027-04-10T16:00",
        80,
        150,
        venue_id=1,
    )
    assert ok_pub is False
    assert ev_pub is None
    assert "Yayınlanmış" in err_pub[0]
    assert services.get_event(draft_edit_db, 11)["title"] == "Yayındaki Etkinlik"

    ok_can, ev_can, err_can = services.update_draft_event(
        draft_edit_db,
        12,
        1,
        "Değişmemeli",
        "Konser",
        "2027-04-11T10:00",
        "2027-04-11T12:00",
        50,
        50,
        venue_id=1,
    )
    assert ok_can is False
    assert ev_can is None
    assert "İptal edilmiş" in err_can[0]
    assert services.get_event(draft_edit_db, 12)["title"] == "İptal Etkinlik"


def test_update_draft_rejects_capacity_over_venue_limit(draft_edit_db):
    ok, ev, errors = services.update_draft_event(
        draft_edit_db,
        10,
        1,
        "Taşan Kapasite",
        "Eğitim",
        "2027-04-10T10:00",
        "2027-04-10T12:00",
        51,
        20,
        venue_id=2,
    )
    assert ok is False
    assert ev is None
    assert "salon kapasitesini (50) aşamaz" in errors[0]
    assert services.get_event(draft_edit_db, 10)["capacity"] == 60


def test_update_draft_rejects_reversed_dates_and_negative_price(draft_edit_db):
    for bad_start, bad_end in [
        ("2027-04-10T12:00", "2027-04-10T10:00"),
        ("2027-04-10T10:00", "2027-04-10T10:00"),
    ]:
        ok_dt, _, err_dt = services.update_draft_event(
            draft_edit_db,
            10,
            1,
            "Geçersiz Tarih",
            "Eğitim",
            bad_start,
            bad_end,
            40,
            10,
            venue_id=1,
        )
        assert ok_dt is False
        assert "sonra olmalıdır" in err_dt[0]

    ok_pr, _, err_pr = services.update_draft_event(
        draft_edit_db,
        10,
        1,
        "Negatif Fiyat",
        "Eğitim",
        "2027-04-10T10:00",
        "2027-04-10T12:00",
        40,
        -1,
        venue_id=1,
    )
    assert ok_pr is False
    assert "negatif olamaz" in err_pr[0]

    # BVA: fiyat 0 ve 1 kabul edilir
    for valid_price in (0, 1):
        ok_p, ev_p, err_p = services.update_draft_event(
            draft_edit_db,
            10,
            1,
            f"Fiyat {valid_price}",
            "Eğitim",
            "2027-04-10T10:00",
            "2027-04-10T12:00",
            40,
            valid_price,
            venue_id=1,
        )
        assert ok_p is True
        assert err_p == []
        assert ev_p["price"] == float(valid_price)


def test_update_draft_checks_same_venue_overlap_with_published_excluding_self(draft_edit_db):
    # Salon 1'de 14:00-16:00 yayında (id=11) -> 15:00-17:00 çakışmalı
    ok_conflict, _, err_conflict = services.update_draft_event(
        draft_edit_db,
        10,
        1,
        "Çakışan Taslak",
        "Eğitim",
        "2027-04-10T15:00",
        "2027-04-10T17:00",
        40,
        10,
        venue_id=1,
    )
    assert ok_conflict is False
    assert "başka bir etkinlik var" in err_conflict[0]

    # Aynı saat (15:00-17:00) farklı salonda (Salon 2) -> izin verilir
    ok_other_venue, ev, err_other = services.update_draft_event(
        draft_edit_db,
        10,
        1,
        "Farklı Salonda",
        "Eğitim",
        "2027-04-10T15:00",
        "2027-04-10T17:00",
        40,
        10,
        venue_id=2,
    )
    assert ok_other_venue is True
    assert err_other == []
    assert ev["venue_id"] == 2
