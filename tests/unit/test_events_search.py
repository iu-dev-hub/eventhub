"""BR-2.6: Başlık/kategori/tarih arama servisi birim testleri."""

import sqlite3

import pytest

from app.events.services import search_events


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE venues (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE events (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            venue_id INTEGER NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            price REAL NOT NULL,
            status TEXT NOT NULL,
            organizer_id INTEGER NOT NULL
        );
        INSERT INTO venues (id, name) VALUES (1, 'Test Salonu');
        INSERT INTO events VALUES
            (101, 'İstanbul Yazılım Zirvesi', 'Eğitim', 1,
             '2026-12-15T10:00', '2026-12-15T12:00', 50, 0, 'published', 10),
            (102, 'Iğdır Müzik Gecesi', 'Konser', 1,
             '2026-12-16T20:00', '2026-12-16T22:00', 50, 100, 'published', 11),
            (103, 'Python Atölyesi', 'Eğitim', 1,
             '2026-12-15T15:00', '2026-12-15T17:00', 20, 0, 'draft', 10),
            (104, 'Gizli Konferans', 'Konferans', 1,
             '2026-12-17T10:00', '2026-12-17T12:00', 20, 0, 'draft', 11),
            (105, 'İstanbul Gizli Taslağı', 'Eğitim', 1,
             '2026-12-15T17:00', '2026-12-15T19:00', 20, 0, 'draft', 11);
        """
    )
    yield connection
    connection.close()


def ids(items):
    return [item["id"] for item in items]


def test_empty_search_shows_only_published_events_for_guest(db):
    result = search_events(db)
    assert ids(result) == [102, 101]
    assert result[1]["venue_name"] == "Test Salonu"


def test_title_contains_search_and_turkish_case_insensitive(db):
    assert ids(search_events(db, q="istanbul")) == [101]
    assert ids(search_events(db, q="IĞDIR")) == [102]
    assert ids(search_events(db, q="yazılım")) == [101]


def test_category_case_insensitive_exact_match(db):
    assert ids(search_events(db, category="EĞİTİM")) == [101]
    assert ids(search_events(db, category="konser")) == [102]
    assert search_events(db, category="Kon") == []


def test_date_filters_by_start_day(db):
    assert ids(search_events(db, date="2026-12-15")) == [101]
    assert ids(search_events(db, date="2026-12-16")) == [102]
    assert search_events(db, date="2026-12-20") == []


def test_combined_filters_and_no_results(db):
    assert ids(search_events(db, q="Müzik", category="Konser", date="2026-12-16")) == [102]
    assert search_events(db, q="Müzik", category="Eğitim", date="2026-12-16") == []


def test_drafts_visible_only_to_owner_or_admin(db):
    assert ids(search_events(db, q="Python", user_id=10, user_role="organizer")) == [103]
    assert search_events(db, q="Gizli", user_id=10, user_role="organizer") == []
    assert ids(search_events(db, q="Gizli", user_id=11, user_role="organizer")) == [105, 104]
    assert ids(search_events(db, q="Gizli", user_id=30, user_role="admin")) == [105, 104]
    assert search_events(db, q="Python", user_id=20, user_role="participant") == []


def test_search_input_is_not_sql_and_wildcards_are_literal(db):
    assert search_events(db, q="' OR 1=1 --") == []
    assert search_events(db, q="%") == []
    assert search_events(db, q="_") == []


@pytest.mark.parametrize("bad_date", ["not-a-date", "2026-02-30", "2026-2-1", "2026-12-15T10:00"])
def test_invalid_dates_do_not_expose_unfiltered_events(db, bad_date):
    assert search_events(db, date=bad_date) == []
