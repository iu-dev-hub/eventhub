"""Unit tests for BackendApiClient and hybrid API + fallback flows (TG-324)."""

import io
import json
import shutil
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import pytest

from mobile_client.services.api_client import BackendApiClient
from mobile_client.services.auth_service import AuthService
from mobile_client.services.checkout_service import CheckoutService
from mobile_client.services.event_service import DEFAULT_API_DIR, EventService
from mobile_client.services.participation_service import ParticipationService


class _FakeHttpResponse:
    def __init__(self, status: int, body: Any) -> None:
        self.status = status
        raw = body if isinstance(body, str) else json.dumps(body)
        self._bytes = raw.encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeOpener:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: List[Dict[str, Any]] = []

    def open(self, req: Any, timeout: float = 3.0) -> _FakeHttpResponse:
        body = json.loads(req.data.decode("utf-8")) if req.data else None
        self.calls.append(
            {
                "method": req.get_method(),
                "url": req.full_url,
                "body": body,
                "timeout": timeout,
            }
        )
        return self._handler(req)


def _http_error(url: str, status: int, payload: Dict[str, Any]) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url=url,
        code=status,
        msg="Error",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(json.dumps(payload).encode("utf-8")),
    )


@pytest.fixture
def isolated_api_dir(tmp_path: Path) -> Path:
    """Depodaki app/api dosyalarının bozulmaması için izole geçici kopya."""
    for name in (
        "events.json",
        "venues.json",
        "seats.json",
        "tickets.json",
        "payments.json",
        "users.json",
    ):
        src = DEFAULT_API_DIR / name
        if src.exists():
            shutil.copy(src, tmp_path / name)
    return tmp_path


def test_api_client_health_and_error_handling():
    """Sağlık kontrolü, 4xx hata ve ağ/zaman aşımı fallback bayrağı doğrulanır."""
    ok_client = BackendApiClient(
        base_url="https://example.test",
        opener=_FakeOpener(lambda _req: _FakeHttpResponse(200, {"status": "ok"})),
    )
    assert ok_client.check_health() is True

    def _timeout(_req: Any) -> _FakeHttpResponse:
        raise TimeoutError("timed out")

    timeout_client = BackendApiClient(base_url="https://example.test", opener=_FakeOpener(_timeout))
    resp_timeout = timeout_client.get("/api/events")
    assert resp_timeout.ok is False
    assert resp_timeout.fallback_needed is True
    assert "zaman aşımına" in resp_timeout.error

    def _bad_json(_req: Any) -> _FakeHttpResponse:
        return _FakeHttpResponse(200, "<html>not-json</html>")

    html_client = BackendApiClient(base_url="https://example.test", opener=_FakeOpener(_bad_json))
    resp_html = html_client.get("/api/events")
    assert resp_html.ok is False
    assert resp_html.fallback_needed is True

    def _conflict(req: Any) -> _FakeHttpResponse:
        raise _http_error(req.full_url, 409, {"error": "Koltuk zaten kilitli."})

    conflict_client = BackendApiClient(
        base_url="https://example.test", opener=_FakeOpener(_conflict)
    )
    resp_conflict = conflict_client.post("/api/seats/lock", {"seats": ["A1"]})
    assert resp_conflict.ok is False
    assert resp_conflict.fallback_needed is False
    assert resp_conflict.error == "Koltuk zaten kilitli."


def test_event_service_uses_remote_api_and_falls_back_to_json(isolated_api_dir: Path):
    """EventService API hazırsa uzak veriyi, 404/ağ hatasında events.json fallback'ini kullanır."""
    remote_client = BackendApiClient(
        base_url="https://example.test",
        opener=_FakeOpener(
            lambda _req: _FakeHttpResponse(
                200,
                {
                    "events": [
                        {
                            "id": 99,
                            "title": "Canlı API Etkinliği",
                            "category": "Teknoloji",
                            "venue_id": 1,
                            "start_time": "2099-01-01T10:00:00Z",
                            "end_time": "2099-01-01T12:00:00Z",
                            "capacity": 50,
                            "price": 100.0,
                            "status": "published",
                            "organizer_id": 1,
                        }
                    ]
                },
            )
        ),
    )
    svc_remote = EventService(
        events_json_path=isolated_api_dir / "events.json",
        api_client=remote_client,
    )
    events = svc_remote.get_events()
    assert len(events) == 1
    assert events[0].title == "Canlı API Etkinliği"

    missing_endpoint_client = BackendApiClient(
        base_url="https://example.test",
        opener=_FakeOpener(
            lambda req: (_ for _ in ()).throw(
                _http_error(req.full_url, 404, {"error": "Not Found"})
            )
        ),
    )
    svc_fallback = EventService(
        events_json_path=isolated_api_dir / "events.json",
        api_client=missing_endpoint_client,
    )
    fallback_events = svc_fallback.get_events()
    assert len(fallback_events) >= 1
    assert svc_fallback.last_fallback_message


def test_auth_service_remote_login_and_timeout_fallback(isolated_api_dir: Path):
    """AuthService önce /accounts/login dener, 401'i yansıtır, ağ hatasında users.json'a düşer."""
    remote_ok = BackendApiClient(
        base_url="https://example.test",
        opener=_FakeOpener(
            lambda _req: _FakeHttpResponse(
                200,
                {
                    "message": "Giriş başarılı.",
                    "user": {
                        "id": 77,
                        "first_name": "Canlı",
                        "last_name": "Kullanıcı",
                        "email": "canli@eventhub.com",
                        "role": "participant",
                        "is_student": False,
                        "approved": True,
                    },
                },
            )
        ),
    )
    auth_ok = AuthService(users_file=isolated_api_dir / "users.json", api_client=remote_ok)
    res_ok = auth_ok.login("canli@eventhub.com", "Secret123!")
    assert res_ok.success is True
    assert res_ok.user is not None
    assert res_ok.user.id == 77

    def _timeout(_req: Any) -> _FakeHttpResponse:
        raise urllib.error.URLError("offline")

    users_data = json.loads((isolated_api_dir / "users.json").read_text(encoding="utf-8"))
    sample_email = next(u["email"] for u in users_data if u.get("approved", True))
    auth_fallback = AuthService(
        users_file=isolated_api_dir / "users.json",
        api_client=BackendApiClient(base_url="https://example.test", opener=_FakeOpener(_timeout)),
    )
    res_fallback = auth_fallback.login(sample_email, "GecerliSifre1!")
    assert res_fallback.success is True


def test_participation_and_checkout_remote_and_fallback(isolated_api_dir: Path):
    """Koltuk kilitleme (/api/seats/lock) ve ödeme (/api/payment/pay) hibrit akışı doğrulanır."""
    events = json.loads((isolated_api_dir / "events.json").read_text(encoding="utf-8"))
    paid_event = next(e for e in events if e["status"] == "published" and float(e["price"]) > 0)
    seats = json.loads((isolated_api_dir / "seats.json").read_text(encoding="utf-8"))
    free_seat = next(
        s["seat_code"]
        for s in seats
        if s["event_id"] == paid_event["id"] and s["status"] == "available"
    )
    now_dt = datetime.now(timezone.utc)
    if now_dt.isoformat() >= paid_event["start_time"]:
        now_dt = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)

    # 409 Conflict from backend /api/seats/lock must stop reservation
    conflict_client = BackendApiClient(
        base_url="https://example.test",
        opener=_FakeOpener(
            lambda req: (
                _FakeHttpResponse(200, paid_event)
                if f"/events/{paid_event['id']}" in req.full_url
                else (_ for _ in ()).throw(
                    _http_error(
                        req.full_url, 409, {"message": "Koltuk(lar) zaten kilitli veya dolu"}
                    )
                )
            )
        ),
    )
    part_conflict = ParticipationService(api_dir=isolated_api_dir, api_client=conflict_client)
    res_conflict = part_conflict.reserve_seats_for_purchase(
        event_id=paid_event["id"],
        seat_codes=[free_seat],
        user_id=99,
        now=now_dt,
    )
    assert res_conflict.success is False
    assert "kilitli" in res_conflict.message

    # Timeout/503 on /api/payment/pay must fall back to local checkout cleanly
    def _pay_503(req: Any) -> _FakeHttpResponse:
        if "/api/payment/pay" in req.full_url:
            raise _http_error(req.full_url, 503, {"message": "Bakım"})
        if "/api/events" in req.full_url:
            return _FakeHttpResponse(200, {"events": events})
        return _FakeHttpResponse(200, paid_event)

    checkout_svc = CheckoutService(
        api_dir=isolated_api_dir,
        api_client=BackendApiClient(base_url="https://example.test", opener=_FakeOpener(_pay_503)),
    )
    checkout_res = checkout_svc.complete_checkout(
        event_id=paid_event["id"],
        category_code="standard",
        quantity=1,
        seat_codes=[free_seat],
        card_holder="Hikmet Ugurlu",
        card_number="4111111111111111",
        expiry="12/29",
        cvv="123",
        user_id=99,
        now=now_dt - timedelta(days=1),
        persist=False,
    )
    assert checkout_res.success is True
    assert checkout_svc.last_fallback_message
