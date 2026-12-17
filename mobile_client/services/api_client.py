"""Backend API client with automatic fallback support for the mobile client (TG-324).

Bu modül Flet içe aktarmaz; yalnızca Python standart kütüphanesi (urllib, http.cookiejar,
json) kullanır. Böylece hem ek bağımlılık gerektirmez hem de CI ortamında Flet olmadan
doğrudan test edilebilir (mobile_client/README.md - test edilebilirlik kuralı).
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.cookiejar import CookieJar
from typing import Any, Callable, Dict, Optional

DEFAULT_API_BASE_URL = "https://eventhub76.pythonanywhere.com"
DEFAULT_API_TIMEOUT_SECONDS = 3.0


@dataclass
class ApiResponse:
    """Backend HTTP isteğinin standartlaştırılmış sonucu."""

    ok: bool
    status_code: int
    data: Any = None
    error: str = ""
    fallback_needed: bool = False


class BackendApiClient:
    """EventHub Flask backend uç noktaları için çerez destekli ve hata toleranslı istemci."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        timeout: Optional[float] = None,
        enabled: Optional[bool] = None,
        opener: Optional[Any] = None,
        strict: bool = False,
    ) -> None:
        self.strict = bool(strict)
        env_url = os.getenv("EVENTHUB_API_URL", "").strip()
        raw_url = base_url if base_url is not None else (env_url or DEFAULT_API_BASE_URL)
        self.base_url = raw_url.rstrip("/")

        if timeout is not None:
            self.timeout = max(0.2, float(timeout))
        else:
            env_timeout = os.getenv("EVENTHUB_API_TIMEOUT", "").strip()
            try:
                self.timeout = (
                    max(0.2, float(env_timeout)) if env_timeout else DEFAULT_API_TIMEOUT_SECONDS
                )
            except ValueError:
                self.timeout = DEFAULT_API_TIMEOUT_SECONDS

        if enabled is not None:
            self.enabled = bool(enabled)
        else:
            env_flag = os.getenv("EVENTHUB_USE_API", "1").strip().lower()
            self.enabled = env_flag not in ("0", "false", "no", "off")

        self.cookie_jar = CookieJar()
        self._opener = opener or urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookie_jar)
        )
        self.last_fallback_reason: str = ""

    def _build_url(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        clean_path = path if path.startswith("/") else f"/{path}"
        url = f"{self.base_url}{clean_path}"
        if params:
            filtered = {k: v for k, v in params.items() if v is not None}
            if filtered:
                url = f"{url}?{urllib.parse.urlencode(filtered, doseq=True)}"
        return url

    def request(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ApiResponse:
        """Backend'e JSON isteği gönderir; ağ/zaman aşımı hatalarında çökmez, fallback işaretler."""
        if not self.enabled or not self.base_url:
            self.last_fallback_reason = (
                "Sunucu adresi yapılandırılmamış."
                if self.strict
                else "Canlı API devre dışı; yerel demo verisi kullanılıyor."
            )
            return ApiResponse(
                ok=False,
                status_code=0,
                error=self.last_fallback_reason,
                fallback_needed=not self.strict,
            )

        url = self._build_url(path, params=params)
        req_headers = {"Accept": "application/json"}
        if headers:
            req_headers.update(headers)

        data_bytes: Optional[bytes] = None
        if json_body is not None:
            data_bytes = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        req = urllib.request.Request(
            url=url,
            data=data_bytes,
            headers=req_headers,
            method=method.upper(),
        )

        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                status = int(getattr(resp, "status", 200))
                raw_text = resp.read().decode("utf-8", errors="replace")
                parsed = self._parse_json(raw_text)
                if parsed is None:
                    self.last_fallback_reason = (
                        "Sunucudan beklenmeyen yanıt alındı."
                        if self.strict
                        else "Sunucudan beklenmeyen yanıt alındı; yerel veriye geçildi."
                    )
                    return ApiResponse(
                        ok=False,
                        status_code=status,
                        error=self.last_fallback_reason,
                        fallback_needed=not self.strict,
                    )
                self.last_fallback_reason = ""
                return ApiResponse(ok=200 <= status < 300, status_code=status, data=parsed)

        except urllib.error.HTTPError as exc:
            status = int(getattr(exc, "code", 500))
            raw_text = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            parsed = self._parse_json(raw_text)
            err_msg = self._extract_error_message(parsed, status, strict=self.strict)
            # strict=True iken yerel mock veriye asla düşülmez.
            needs_fallback = (not self.strict) and (status in (404, 405) or status >= 500)
            if needs_fallback:
                self.last_fallback_reason = err_msg
            return ApiResponse(
                ok=False,
                status_code=status,
                data=parsed,
                error=err_msg,
                fallback_needed=needs_fallback,
            )

        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            self.last_fallback_reason = (
                "Sunucuya bağlanılamadı veya istek zaman aşımına uğradı."
                if self.strict
                else "Sunucuya bağlanılamadı veya istek zaman aşımına uğradı; "
                "yerel demo verisiyle devam ediliyor."
            )
            return ApiResponse(
                ok=False,
                status_code=0,
                error=self.last_fallback_reason,
                fallback_needed=not self.strict,
            )

    def get(
        self,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ApiResponse:
        """GET isteği gönderir."""
        return self.request("GET", path, params=params, headers=headers)

    def post(
        self,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ApiResponse:
        """POST JSON isteği gönderir."""
        return self.request("POST", path, json_body=json_body, headers=headers)

    def check_health(self) -> bool:
        """Sunucu sağlık kontrolü (GET /api/health -> {'status': 'ok'})."""
        resp = self.get("/api/health")
        return resp.ok and isinstance(resp.data, dict) and resp.data.get("status") == "ok"

    @staticmethod
    def _parse_json(raw_text: str) -> Any:
        text = (raw_text or "").strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _extract_error_message(parsed: Any, status_code: int, *, strict: bool = False) -> str:
        if isinstance(parsed, dict):
            for key in ("error", "message"):
                val = parsed.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        if status_code >= 500:
            return (
                "Sunucu geçici olarak yanıt veremiyor."
                if strict
                else "Sunucu geçici olarak yanıt veremiyor; yerel veriye geçildi."
            )
        if status_code in (404, 405):
            return (
                "İlgili API uç noktası bulunamadı."
                if strict
                else "İlgili API uç noktası sunucuda henüz hazır değil; yerel veriye geçildi."
            )
        return f"İstek sunucu tarafından reddedildi (HTTP {status_code})."


def resolve_optional_api_client(
    api_client: Optional[BackendApiClient] = None,
    has_custom_local_path: bool = False,
) -> Optional[BackendApiClient]:
    """Birim testlerde yerel yol verilmediyse ve API açıkça isteniyorsa istemci döndürür."""
    if api_client is not None:
        return api_client
    if has_custom_local_path:
        return None
    if os.getenv("EVENTHUB_API_URL", "").strip():
        return BackendApiClient()
    return None


def safe_call_with_fallback(
    remote_fn: Callable[[], ApiResponse],
    fallback_fn: Callable[[str], Any],
) -> Any:
    """Önce uzak API'yi dener; ağ/404/5xx durumunda otomatik fallback çalıştırır."""
    resp = remote_fn()
    if resp.fallback_needed:
        return fallback_fn(resp.error)
    return resp
