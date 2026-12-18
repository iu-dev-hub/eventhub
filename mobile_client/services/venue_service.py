"""Venue management and JSON persistence service for EventHub mobile client (BR-2.1).

Bu modül Flet içe aktarmaz; böylece tüm iş kuralları ve validasyonlar CI'da
Flet kurulu olmadan da test edilebilir (mobile_client/README.md).
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mobile_client.core.constants import (
    MAX_VENUE_ADDRESS_LENGTH,
    MAX_VENUE_NAME_LENGTH,
)
from mobile_client.models.user import User
from mobile_client.models.venue import Venue
from mobile_client.services.api_client import BackendApiClient, resolve_optional_api_client

DEFAULT_VENUES_JSON_PATH = Path(__file__).resolve().parents[2] / "app" / "api" / "venues.json"


@dataclass
class VenueResult:
    """Salon ekleme ve listeleme işlemlerinin standart dönüş modeli."""

    success: bool
    message: str = ""
    error_code: str = ""
    venue: Optional[Venue] = None
    field_errors: Optional[Dict[str, str]] = None


def dict_to_venue(data: Dict[str, Any]) -> Venue:
    """JSON sözlüğünü Venue model nesnesine dönüştürür."""
    return Venue(
        id=int(data["id"]),
        name=str(data.get("name", "")).strip(),
        address=str(data.get("address", "")).strip(),
        capacity=int(data.get("capacity", 0)),
    )


def validate_venue_name(name: str) -> Tuple[bool, str]:
    """Salon adını doğrular (BR-2.1)."""
    if not isinstance(name, str) or not name.strip():
        return False, "Salon adı boş bırakılamaz."
    if len(name.strip()) > MAX_VENUE_NAME_LENGTH:
        return False, f"Salon adı en fazla {MAX_VENUE_NAME_LENGTH} karakter olabilir."
    return True, ""


def validate_venue_address(address: str) -> Tuple[bool, str]:
    """Salon adresini doğrular (BR-2.1)."""
    if not isinstance(address, str) or not address.strip():
        return False, "Salon adresi boş bırakılamaz."
    if len(address.strip()) > MAX_VENUE_ADDRESS_LENGTH:
        return False, f"Salon adresi en fazla {MAX_VENUE_ADDRESS_LENGTH} karakter olabilir."
    return True, ""


def validate_venue_capacity(capacity: Any) -> Tuple[bool, str]:
    """Salon kapasitesinin pozitif tam sayı olduğunu doğrular (BR-2.1)."""
    if isinstance(capacity, bool) or capacity is None or str(capacity).strip() == "":
        return False, "Salon kapasitesi boş bırakılamaz."
    try:
        cap_val = int(str(capacity).strip())
    except ValueError:
        return False, "Salon kapasitesi geçerli bir tam sayı olmalıdır."
    if cap_val < 1:
        return False, "Salon kapasitesi en az 1 olmalıdır."
    return True, ""


class VenueService:
    """Backend API (/api/venues) ve birim testler için yerel JSON destekli salon servisi."""

    def __init__(
        self,
        venues_file: Optional[Path] = None,
        api_client: Optional[BackendApiClient] = None,
    ) -> None:
        self.venues_file = Path(venues_file) if venues_file else DEFAULT_VENUES_JSON_PATH
        self.api_client = resolve_optional_api_client(
            api_client=api_client,
            has_custom_local_path=venues_file is not None,
        )

    def load_venues(self) -> List[Dict[str, Any]]:
        """Sunucu API'si aktifse /api/venues üzerinden, değilse yerel JSON'dan okur."""
        if self.api_client is not None:
            resp = self.api_client.get("/api/venues")
            if (
                resp.ok
                and isinstance(resp.data, dict)
                and isinstance(resp.data.get("venues"), list)
            ):
                return resp.data["venues"]
            if self.api_client.strict or not resp.fallback_needed:
                return []
        if not self.venues_file.exists():
            return []
        with open(self.venues_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            raise ValueError("Salon veri dosyası geçerli bir liste formatında değil.")
        return data

    def _save_venues(self, venues: List[Dict[str, Any]]) -> None:
        """Salon listesini json.dump ile venues.json dosyasına kaydeder."""
        self.venues_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.venues_file, "w", encoding="utf-8") as f:
            json.dump(venues, f, ensure_ascii=False, indent=2)

    def list_venues(self) -> List[Venue]:
        """Tüm salonları Venue nesneleri olarak döndürür."""
        venues: List[Venue] = []
        for record in self.load_venues():
            if isinstance(record, dict) and "id" in record:
                try:
                    venues.append(dict_to_venue(record))
                except (KeyError, TypeError, ValueError):
                    continue
        return venues

    def create_venue(
        self,
        name: str,
        address: str,
        capacity: Any,
        acting_user: Optional[User] = None,
    ) -> VenueResult:
        """Yalnızca admin yetkisiyle yeni salon doğrular ve venues.json'a kaydeder (BR-2.1)."""
        if acting_user is None or acting_user.role != "admin":
            return VenueResult(
                success=False,
                error_code="forbidden",
                message="Salon ekleme işlemi yalnızca yöneticiler "
                "(admin) tarafından yapılabilir (BR-2.1).",
            )

        field_errors: Dict[str, str] = {}
        checks = [
            ("name", validate_venue_name(name)),
            ("address", validate_venue_address(address)),
            ("capacity", validate_venue_capacity(capacity)),
        ]
        for field_name, (ok, err_msg) in checks:
            if not ok:
                field_errors[field_name] = err_msg

        if field_errors:
            first_msg = next(iter(field_errors.values()))
            return VenueResult(
                success=False,
                error_code="validation_error",
                message=first_msg,
                field_errors=field_errors,
            )

        cleaned_name = name.strip()
        cleaned_address = address.strip()
        cap_val = int(str(capacity).strip())

        if self.api_client is not None:
            resp = self.api_client.post(
                "/api/venues",
                json_body={
                    "name": cleaned_name,
                    "address": cleaned_address,
                    "capacity": cap_val,
                },
            )
            if resp.ok and isinstance(resp.data, dict) and isinstance(resp.data.get("venue"), dict):
                venue_obj = dict_to_venue(resp.data["venue"])
                return VenueResult(
                    success=True,
                    message=f"'{venue_obj.name}' salonu başarıyla kaydedildi.",
                    venue=venue_obj,
                )
            if self.api_client.strict or not resp.fallback_needed:
                err_code = "duplicate_name" if resp.status_code == 409 else "api_error"
                if resp.status_code in (401, 403):
                    err_code = "forbidden"
                return VenueResult(
                    success=False,
                    error_code=err_code,
                    message=resp.error or "Salon sunucuya kaydedilemedi.",
                    field_errors={"name": resp.error} if resp.status_code == 409 else None,
                )

        try:
            venues = self.load_venues()
        except (OSError, ValueError, json.JSONDecodeError):
            return VenueResult(
                success=False,
                error_code="storage_error",
                message="Salon verileri okunamadı. Lütfen tekrar deneyin.",
            )

        if any(str(v.get("name", "")).strip().lower() == cleaned_name.lower() for v in venues):
            return VenueResult(
                success=False,
                error_code="duplicate_name",
                message="Bu isimde bir salon zaten mevcut.",
                field_errors={"name": "Bu isimde bir salon zaten mevcut."},
            )

        next_id = max((int(v.get("id", 0)) for v in venues if isinstance(v, dict)), default=0) + 1
        new_record: Dict[str, Any] = {
            "id": next_id,
            "name": cleaned_name,
            "address": cleaned_address,
            "capacity": cap_val,
        }
        venues.append(new_record)

        try:
            self._save_venues(venues)
        except OSError:
            return VenueResult(
                success=False,
                error_code="storage_error",
                message="Salon veritabanına (venues.json) kaydedilemedi.",
            )

        return VenueResult(
            success=True,
            message=f"'{cleaned_name}' salonu başarıyla kaydedildi.",
            venue=dict_to_venue(new_record),
        )
