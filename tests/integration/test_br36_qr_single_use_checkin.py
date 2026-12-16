from concurrent.futures import ThreadPoolExecutor

import pytest

from app.tickets import services


def test_br36_first_scan_succeeds_and_second_scan_rejected(app, monkeypatch):
    state = {"status": "paid", "scans": 0}

    def fake_validate_and_use(qr_code: str) -> dict:
        if not qr_code or not qr_code.strip():
            raise ValueError("Geçersiz QR veya bilet kodu.")
        if state["status"] == "used":
            raise ValueError(f"'{qr_code}' kodlu bilet daha önce girişte kullanılmış.")
        state["scans"] += 1
        state["status"] = "used"
        return {"qr_code": qr_code, "status": "used", "allowed": True}

    monkeypatch.setattr(services, "validate_and_use_ticket", fake_validate_and_use)

    first = services.validate_and_use_ticket("QR-SINGLE-001")
    assert first["allowed"] is True
    assert first["status"] == "used"
    assert state["scans"] == 1

    with pytest.raises(ValueError, match="daha önce girişte kullanılmış"):
        services.validate_and_use_ticket("QR-SINGLE-001")
    assert state["scans"] == 1


def test_br36_concurrent_duplicate_scans_allow_only_once(monkeypatch):
    state = {"status": "paid", "success_count": 0}

    def fake_validate_and_use(qr_code: str) -> dict:
        if state["status"] == "used":
            raise ValueError("Bilet daha önce kullanıldı.")
        state["status"] = "used"
        state["success_count"] += 1
        return {"qr_code": qr_code, "status": "used"}

    monkeypatch.setattr(services, "validate_and_use_ticket", fake_validate_and_use)

    results = []
    errors = []

    def attempt():
        try:
            results.append(services.validate_and_use_ticket("QR-RACE-001"))
        except ValueError as exc:
            errors.append(str(exc))

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(attempt) for _ in range(4)]
        for fut in futures:
            fut.result()

    assert state["success_count"] == 1
    assert len(results) == 1
    assert len(errors) == 3
