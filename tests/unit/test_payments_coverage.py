"""Ödeme servisi sınır durumları ve hata yolları için ek birim testleri (TG-280).

Teknikler: Denklik sınıfı bölümleme, sınır değer analizi ve hata enjeksiyonu.
"""

import sqlite3
from datetime import datetime, timedelta

import pytest

from app import create_app
from app.core.db import init_db
from app.payments import services


@pytest.fixture
def app(tmp_path, monkeypatch):
    """Her test için yalıtılmış geçici veritabanı ve log dosyası."""
    monkeypatch.setattr(services, "LOG_FILE", tmp_path / "payment_logs.json")
    services.clear_failed_attempts()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})
    with app.app_context():
        init_db()
    yield app
    services.clear_failed_attempts()


@pytest.mark.parametrize(
    "raw_card, expected",
    [
        (None, ""),  # Geçersiz tür sınıfı: None
        (4242424242424242, ""),  # Geçersiz tür sınıfı: sayısal değer
        ("", ""),  # Sınır: boş metin
        (" 4242-4242 4242-4242 ", "4242424242424242"),  # Geçerli sınıf: boşluk/tire temizliği
    ],
)
def test_sanitize_card_number_variants(raw_card, expected):
    """Geçerli ve geçersiz türdeki kart girdileri doğru biçimde temizlenir."""
    assert services.sanitize_card_number(raw_card) == expected


def test_rate_limit_outside_app_context_and_boundaries():
    """Uygulama bağlamı dışında hız sınırı sayaçları sınır değerlerde doğru çalışır."""
    services.clear_failed_attempts()
    client_id = "unit-client-1"
    base_time = datetime(2026, 12, 6, 12, 0, 0)

    # Sınır: MAX_FAILED_ATTEMPTS - 1 (4 başarısız deneme sonrası hâlâ izinli)
    for idx in range(services.MAX_FAILED_ATTEMPTS - 1):
        services.record_failed_attempt(client_id, now=base_time + timedelta(seconds=idx))
    assert services.check_rate_limit(client_id, now=base_time + timedelta(seconds=10)) is True

    # Sınır: MAX_FAILED_ATTEMPTS (5. başarısız denemede limit aşılır)
    services.record_failed_attempt(client_id, now=base_time + timedelta(seconds=10))
    assert services.check_rate_limit(client_id, now=base_time + timedelta(seconds=11)) is False

    # Pencere süresi dolunca (FAILED_WINDOW_SECONDS + 1 sn) yeniden izin verilir
    after_window = base_time + timedelta(seconds=10 + services.FAILED_WINDOW_SECONDS + 1)
    assert services.check_rate_limit(client_id, now=after_window) is True

    services.clear_failed_attempts()
    assert services._FAILED_ATTEMPTS == {}


def test_lock_seats_retries_transient_database_lock(app, monkeypatch):
    """BEGIN IMMEDIATE geçici kilit hatası aldığında tekrar deneyip başarılı olur."""
    with app.app_context():
        real_db = services.get_db()
        attempts = {"count": 0}
        orig_execute = real_db.execute

        class FakeConn:
            def execute(self, sql, params=()):
                if sql == "BEGIN IMMEDIATE" and attempts["count"] < 2:
                    attempts["count"] += 1
                    raise sqlite3.OperationalError("database is locked")
                return orig_execute(sql, params)

            def commit(self):
                return real_db.commit()

            def rollback(self):
                return real_db.rollback()

        monkeypatch.setattr(services, "get_db", lambda: FakeConn())
        monkeypatch.setattr("time.sleep", lambda _sec: None)

        ok, taken, expires = services.lock_seats(["R1"])
        assert ok is True
        assert taken is None
        assert expires is not None
        assert attempts["count"] == 2


def test_lock_seats_raises_after_max_lock_retries(app, monkeypatch):
    """5 denemenin tamamında veritabanı kilitli kalırsa OperationalError yükselir."""
    with app.app_context():

        class AlwaysLockedConn:
            def execute(self, sql, params=()):
                raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(services, "get_db", lambda: AlwaysLockedConn())
        monkeypatch.setattr("time.sleep", lambda _sec: None)

        with pytest.raises(sqlite3.OperationalError, match="locked"):
            services.lock_seats(["R2"])


@pytest.mark.parametrize(
    "fn_call",
    [
        lambda: services.lock_seats(["E1"]),
        lambda: services.unlock_seats(["E1"]),
        lambda: services.get_seats_status(["E1"]),
        lambda: services.process_payment("4242424242424242", 100, ["E1"]),
    ],
)
def test_service_functions_rollback_on_sqlite_error(app, monkeypatch, fn_call):
    """İşlem sırasında sqlite3.Error oluşursa tüm servisler rollback yapıp hatayı iletir."""
    with app.app_context():
        rollback_called = {"flag": False}

        class BrokenConn:
            def execute(self, sql, params=()):
                if sql == "BEGIN IMMEDIATE":
                    return None
                raise sqlite3.Error("simulated failure")

            def rollback(self):
                rollback_called["flag"] = True

            def commit(self):
                raise AssertionError("commit olmamalı")

        monkeypatch.setattr(services, "get_db", lambda: BrokenConn())

        with pytest.raises(sqlite3.Error, match="simulated failure"):
            fn_call()
        assert rollback_called["flag"] is True
