"""Events create form styles and E2E selector compatibility."""

from pathlib import Path

import pytest

from app.core.db import get_db


@pytest.fixture
def approved_organizer(app, client):
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, organizer_approved) "
            "VALUES (510, 'events-ui@example.com', 'hash', 'organizer', 1)"
        )
        db.execute(
            "INSERT INTO venues (id, name, address, capacity) "
            "VALUES (510, 'UI Test Salonu', 'Test Adresi', 100)"
        )
        db.commit()
    with client.session_transaction() as sess:
        sess['user_id'] = 510
        sess['user_email'] = 'events-ui@example.com'
        sess['user_role'] = 'organizer'
    return client


def test_event_create_form_is_styled_without_bootstrap(approved_organizer):
    response = approved_organizer.get('/events/create', headers={'Accept': 'text/html'})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'event-create-card' in html
    assert 'max-width: 720px' in html
    assert 'background-color: #F7F8FC' in html
    assert 'container mt-4' not in html
    assert 'form-control' not in html
    assert 'get_flashed_messages' not in html


def test_event_create_form_preserves_fields_and_price_preview(approved_organizer):
    response = approved_organizer.get('/events/create')
    html = response.get_data(as_text=True)
    for name in ('title', 'category', 'venue_id', 'start_time', 'end_time', 'capacity', 'price'):
        assert f'name="{name}"' in html
    for caption in (
        'Etkinlik Başlığı', 'Kategori', 'Salon', 'Başlangıç Tarihi ve Saati',
        'Bitiş Tarihi ve Saati', 'Etkinlik Kapasitesi', 'Bilet Fiyatı (TL)',
    ):
        assert caption in html
    assert 'id="venue" name="venue_id"' in html
    assert 'UI Test Salonu' in html
    assert 'Taslak Kaydet' in html
    assert 'id="price_text"' in html
    assert 'oninput="checkPrice()"' in html
    assert 'function checkPrice()' in html


def test_form_template_does_not_consume_flash_messages_twice():
    project_root = Path(__file__).resolve().parents[2]
    template = (project_root / 'app/templates/events/create.html').read_text(encoding='utf-8')
    assert 'get_flashed_messages' not in template
    assert '{% extends "base.html" %}' in template
