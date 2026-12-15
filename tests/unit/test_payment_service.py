"""Ödeme işleme servisi için izole birim testleri (TG-202, Tasks #248-#253).

Kapsam:
- Başarılı ödeme, sunucu tutar hesabı, rezervasyon/bilet üretimi ve loglama (#248)
- Başarısız ödeme, eksik/hatalı parametre ve sıfır/negatif tutar reddi (#249)
- Mükerrer işlem engelleme / idempotency (#250)
- Koltuk kilidi sahipliği ve süre doğrulama (#251)
- Ödeme sağlayıcısı ve veritabanı bağımlılıklarının mock/stub ile izolasyonu (#252)
"""

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app import create_app
from app.core.db import get_db, init_db
from app.payments import services
from tests.payment_test_utils import seed_payment_data

VALID_CARD = "4242424242424242"
NO_BALANCE_CARD = "1111111111110000"


@pytest.fixture
def payment_app(tmp_path, monkeypatch):
    """Ödeme servisi testleri için izole Flask uygulaması ve geçici veritabanı."""
    log_path = tmp_path / "payment_logs.json"
    monkeypatch.setattr(services, "LOG_FILE", log_path)
    services.clear_failed_attempts()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})
    with app.app_context():
        init_db()
        seed_payment_data()
    return app


# --- #248: Başarılı ödeme senaryoları ---


def test_process_payment_uses_server_price_and_creates_ticket_and_log(
    payment_app, monkeypatch, tmp_path
):
    """İstemci tutarı farklı olsa bile sunucu fiyatı uygulanır; rezervasyon ve log oluşur."""
    mock_gateway = MagicMock()
    mock_gateway.charge.return_value = {
        "success": True,
        "error_code": None,
        "message": "Ödeme başarılı",
        "transaction_id": "TXN-MOCK-1",
    }
    monkeypatch.setattr(services, "get_payment_gateway", lambda: mock_gateway)

    with payment_app.app_context():
        fixed_now = datetime(2026, 12, 25, 10, 0, 0)
        ok, _, _ = services.lock_seats(["A1", "A2"], event_id=1, user_id=7, now=fixed_now)
        assert ok is True

        # Etkinlik fiyatı 100 TL * 2 koltuk = 200.0 TL; istemci 1 TL gönderse bile 200 çekilir
        res = services.process_payment(
            VALID_CARD,
            1,
            ["A1", "A2"],
            event_id=1,
            user_id=7,
            idempotency_key="unit-success-1",
            now=fixed_now,
        )

        assert res["success"] is True
        assert res["ticketCode"].startswith("T")
        assert res["reservationId"] is not None
        assert res["seats"] == ["A1", "A2"]
        mock_gateway.charge.assert_called_once_with(VALID_CARD, amount=200.0)

        db = get_db()
        payment_row = db.execute("SELECT * FROM payments ORDER BY id DESC LIMIT 1").fetchone()
        assert payment_row["amount"] == 200.0
        assert payment_row["card_last4"] == "4242"
        assert payment_row["success"] == 1

        res_row = db.execute(
            "SELECT * FROM reservations WHERE id = ?", (res["reservationId"],)
        ).fetchone()
        assert res_row["ticket_code"] == res["ticketCode"]
        assert res_row["status"] == "confirmed"

        seat_rows = db.execute(
            "SELECT status, locked_by, locked_until FROM seats "
            "WHERE event_id = 1 AND seat_code IN ('A1', 'A2')"
        ).fetchall()
        assert all(
            r["status"] == "sold" and r["locked_by"] is None and r["locked_until"] is None
            for r in seat_rows
        )

    logs = json.loads((tmp_path / "payment_logs.json").read_text(encoding="utf-8"))
    assert len(logs) == 1
    assert logs[0]["success"] is True
    assert logs[0]["koltuklar"] == ["A1", "A2"]


# --- #249: Başarısız ödeme ve geçersiz parametre/tutar senaryoları ---


@pytest.mark.parametrize("bad_amount", [0, -1, -100.5, "abc", True, float("nan")])
def test_process_payment_rejects_zero_negative_or_invalid_amount(
    payment_app, monkeypatch, bad_amount
):
    """Sıfır, negatif veya sayısal olmayan tutar reddedilir ve gateway çağrılmaz."""
    mock_gateway = MagicMock()
    monkeypatch.setattr(services, "get_payment_gateway", lambda: mock_gateway)

    with payment_app.app_context():
        services.lock_seats(["B1"], event_id=1, user_id=7)
        res = services.process_payment(VALID_CARD, bad_amount, ["B1"], event_id=1, user_id=7)

        assert res["success"] is False
        assert "Geçersiz ödeme tutarı" in res["message"]
        mock_gateway.charge.assert_not_called()

        db = get_db()
        assert db.execute("SELECT COUNT(*) AS c FROM reservations").fetchone()["c"] == 0


def test_process_payment_rejects_free_event_paid_checkout(payment_app, monkeypatch):
    """Fiyatı 0 TL olan etkinlik için ücretli ödeme adımı reddedilir (BR-4.6)."""
    mock_gateway = MagicMock()
    monkeypatch.setattr(services, "get_payment_gateway", lambda: mock_gateway)

    with payment_app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO events (id, title, category, venue_id, start_time, end_time, "
            "capacity, price, status, organizer_id) "
            "VALUES (2, 'Free Event', 'Test', 1, '2027-01-01 10:00:00', "
            "'2027-01-01 12:00:00', 50, 0, 'published', 7)"
        )
        db.commit()
        services.lock_seats(["F1"], event_id=2, user_id=7)
        res = services.process_payment(VALID_CARD, 100, ["F1"], event_id=2, user_id=7)

        assert res["success"] is False
        assert "Geçersiz ödeme tutarı" in res["message"]
        mock_gateway.charge.assert_not_called()


@pytest.mark.parametrize("bad_seats", [[], None, ["A1", "A1"]])
def test_process_payment_rejects_missing_or_duplicate_seats(payment_app, bad_seats):
    """Boş, eksik veya tekrarlı koltuk listesi reddedilir."""
    with payment_app.app_context():
        res = services.process_payment(VALID_CARD, 100, bad_seats, event_id=1, user_id=7)
    assert res["success"] is False
    assert res["message"] == "Koltuk seçimi geçersiz"


def test_process_payment_rejects_unknown_event(payment_app):
    """Var olmayan etkinlik için ödeme reddedilir."""
    with payment_app.app_context():
        res = services.process_payment(VALID_CARD, 100, ["A1"], event_id=9999, user_id=7)
    assert res["success"] is False
    assert res["message"] == "Etkinlik bulunamadı"


def test_process_payment_rejects_invalid_card_and_insufficient_balance(payment_app):
    """Geçersiz kart ve yetersiz bakiye durumlarında bilet/rezervasyon oluşturulmaz."""
    with payment_app.app_context():
        services.lock_seats(["C1", "C2"], event_id=1, user_id=7)

        bad_card_res = services.process_payment("1234", 100, ["C1"], event_id=1, user_id=7)
        assert bad_card_res["success"] is False
        assert bad_card_res["message"] == "Geçersiz kart"

        low_bal_res = services.process_payment(NO_BALANCE_CARD, 100, ["C2"], event_id=1, user_id=7)
        assert low_bal_res["success"] is False
        assert low_bal_res["message"] == "Yetersiz bakiye"

        db = get_db()
        assert db.execute("SELECT COUNT(*) AS c FROM reservations").fetchone()["c"] == 0
        assert db.execute("SELECT COUNT(*) AS c FROM payments").fetchone()["c"] == 2


# --- #250: Mükerrer ödeme (Idempotency) testleri ---


def test_process_payment_idempotency_skips_second_gateway_charge(payment_app, monkeypatch):
    """Aynı idempotency_key tekrar gönderildiğinde gateway ikinci kez çağrılmaz."""
    mock_gateway = MagicMock()
    mock_gateway.charge.return_value = {
        "success": True,
        "error_code": None,
        "message": "Ödeme başarılı",
        "transaction_id": "TXN-IDEMP",
    }
    monkeypatch.setattr(services, "get_payment_gateway", lambda: mock_gateway)

    with payment_app.app_context():
        services.lock_seats(["D1"], event_id=1, user_id=7)
        first = services.process_payment(
            VALID_CARD, 100, ["D1"], event_id=1, user_id=7, idempotency_key="idem-unit-01"
        )
        second = services.process_payment(
            VALID_CARD, 100, ["D1"], event_id=1, user_id=7, idempotency_key="idem-unit-01"
        )

        assert first["success"] is True
        assert second["success"] is True
        assert second["idempotent"] is True
        assert second["reservationId"] == first["reservationId"]
        assert second["ticketCode"] == first["ticketCode"]
        assert mock_gateway.charge.call_count == 1

        db = get_db()
        assert db.execute("SELECT COUNT(*) AS c FROM reservations").fetchone()["c"] == 1
        assert db.execute("SELECT COUNT(*) AS c FROM payments").fetchone()["c"] == 1


# --- #251: Koltuk kilidi doğrulama testleri ---


def test_seat_lock_validation_blocks_unlocked_expired_and_other_user_locks(
    payment_app, monkeypatch
):
    """Kilitsiz, süresi dolmuş ve başka kullanıcıya ait kilitler ödemeye izin vermez."""
    mock_gateway = MagicMock()
    monkeypatch.setattr(services, "get_payment_gateway", lambda: mock_gateway)
    start = datetime(2026, 10, 1, 12, 0, 0)

    with payment_app.app_context():
        # 1. Kilitsiz koltuk
        res_unlocked = services.process_payment(
            VALID_CARD, 100, ["L1"], event_id=1, user_id=7, now=start
        )
        assert res_unlocked == {"success": False, "message": "Koltuk kilitli değil"}

        # 2. Başka kullanıcıya ait aktif kilit
        services.lock_seats(["L2"], event_id=1, now=start, user_id=7)
        res_other = services.process_payment(
            VALID_CARD,
            100,
            ["L2"],
            event_id=1,
            user_id=8,
            now=start + timedelta(minutes=2),
        )
        assert res_other["success"] is False
        assert "başka bir kullanıcı" in res_other["message"]

        # 3. Süresi dolmuş kilit
        res_expired = services.process_payment(
            VALID_CARD,
            100,
            ["L2"],
            event_id=1,
            user_id=7,
            now=start + timedelta(minutes=15),
        )
        assert res_expired == {"success": False, "message": "Koltuk kilitli değil"}

        assert mock_gateway.charge.call_count == 0

        # 4. Geçerli kilit
        services.lock_seats(["L3"], event_id=1, now=start, user_id=7)
        mock_gateway.charge.return_value = {
            "success": True,
            "error_code": None,
            "message": "Ödeme başarılı",
            "transaction_id": "TXN-VALID",
        }
        res_valid = services.process_payment(
            VALID_CARD,
            100,
            ["L3"],
            event_id=1,
            user_id=7,
            now=start + timedelta(minutes=5),
        )
        assert res_valid["success"] is True
        mock_gateway.charge.assert_called_once()


# --- #252: Harici servislerin ve DB'nin stub/mock ile tam izolasyonu ---


def test_process_payment_isolated_with_stub_db_and_mock_gateway(monkeypatch):
    """Gerçek SQLite ve gerçek ödeme sağlayıcısı olmadan servis mantığını izole test eder."""

    class _FakeCursor:
        def __init__(self, row=None, lastrowid=1):
            self._row = row
            self.lastrowid = lastrowid

        def fetchone(self):
            return self._row

    class _FakeDB:
        def __init__(self):
            self.commands = []
            self.committed = False
            self.rolled_back = False

        def execute(self, sql, params=()):
            self.commands.append((sql, params))
            if "FROM events" in sql:
                return _FakeCursor({"price": 75.0})
            if "FROM seats" in sql:
                return _FakeCursor(
                    {
                        "status": "locked",
                        "locked_until": "2099-01-01T00:00:00",
                        "locked_by": 15,
                    }
                )
            if "INSERT INTO payments" in sql:
                return _FakeCursor(lastrowid=12)
            if "INSERT INTO reservations" in sql:
                return _FakeCursor(lastrowid=34)
            return _FakeCursor()

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

    fake_db = _FakeDB()
    mock_gateway = MagicMock()
    mock_gateway.charge.return_value = {
        "success": True,
        "error_code": None,
        "message": "Ödeme başarılı",
        "transaction_id": "TXN-ISOLATED",
    }

    services.clear_failed_attempts()
    monkeypatch.setattr(services, "get_db", lambda: fake_db)
    monkeypatch.setattr(services, "get_payment_gateway", lambda: mock_gateway)
    monkeypatch.setattr(services, "_export_log", lambda db: None)

    result = services.process_payment(
        VALID_CARD,
        150,
        ["S1", "S2"],
        event_id=3,
        user_id=15,
        now=datetime(2026, 12, 1, 10, 0, 0),
    )

    assert result["success"] is True
    assert result["ticketCode"] == "T00012"
    assert result["reservationId"] == 34
    assert fake_db.committed is True
    assert fake_db.rolled_back is False
    mock_gateway.charge.assert_called_once_with(VALID_CARD, amount=150.0)


def test_process_payment_handles_gateway_decline_without_reservation(monkeypatch):
    """Sağlayıcı hata/red döndüğünde rezervasyon ve bilet ekleme sorguları çalışmaz."""

    class _FakeCursor:
        def __init__(self, row=None, lastrowid=1):
            self._row = row
            self.lastrowid = lastrowid

        def fetchone(self):
            return self._row

    class _FakeDB:
        def __init__(self):
            self.sqls = []
            self.committed = False

        def execute(self, sql, params=()):
            self.sqls.append(sql)
            if "FROM events" in sql:
                return _FakeCursor({"price": 50.0})
            if "FROM seats" in sql:
                return _FakeCursor(
                    {
                        "status": "locked",
                        "locked_until": "2099-01-01T00:00:00",
                        "locked_by": 9,
                    }
                )
            return _FakeCursor(lastrowid=5)

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    fake_db = _FakeDB()
    mock_gateway = MagicMock()
    mock_gateway.charge.return_value = {
        "success": False,
        "error_code": "GATEWAY_ERROR",
        "message": "Sağlayıcı hatası",
        "transaction_id": None,
    }

    services.clear_failed_attempts()
    monkeypatch.setattr(services, "get_db", lambda: fake_db)
    monkeypatch.setattr(services, "get_payment_gateway", lambda: mock_gateway)
    monkeypatch.setattr(services, "_export_log", lambda db: None)

    result = services.process_payment(
        VALID_CARD,
        50,
        ["K9"],
        event_id=1,
        user_id=9,
        now=datetime(2026, 12, 1, 10, 0, 0),
    )

    assert result == {"success": False, "message": "Sağlayıcı hatası"}
    assert fake_db.committed is True
    assert not any("INSERT INTO reservations" in s for s in fake_db.sqls)
    assert not any("INSERT INTO reservation_seats" in s for s in fake_db.sqls)


def test_migrate_seat_lock_owner_adds_locked_by_column(tmp_path):
    """Mevcut veritabanlarında seats tablosuna locked_by sütunu güvenle eklenir (#241)."""
    import sqlite3

    from app.core.db import _migrate_seat_lock_owner

    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT)")
    conn.execute(
        "CREATE TABLE seats ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "event_id INTEGER NOT NULL, "
        "seat_code TEXT NOT NULL, "
        "status TEXT NOT NULL DEFAULT 'available', "
        "locked_until TEXT)"
    )
    conn.commit()

    _migrate_seat_lock_owner(conn)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(seats)")}
    conn.close()
    assert "locked_by" in columns
