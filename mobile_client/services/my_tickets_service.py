"""My Tickets listing (active/past tabs), QR detail, and ticket cancellation service (TG-254).

Bu modül Flet içe aktarmaz; böylece bilet listeleme, aktif/geçmiş ayrımı ve
bilet iptal kuralları (BR-4.4) CI ortamında Flet kurulmadan doğrudan test
edilebilir (mobile_client/README.md - test edilebilirlik kuralı).
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from mobile_client.core.constants import (
    REFUND_2_6DAYS_THRESHOLD,
    REFUND_7DAYS_THRESHOLD,
    TICKET_STATUSES,
)
from mobile_client.models.ticket import Ticket
from mobile_client.services.api_client import BackendApiClient, resolve_optional_api_client
from mobile_client.services.event_service import DEFAULT_API_DIR, parse_iso_datetime
from mobile_client.services.participation_service import dict_to_ticket

ACTIVE_STATUSES = ("paid", "reserved")
PAST_STATUSES = ("used", "refunded", "cancelled")


@dataclass
class TicketDisplayItem:
    """Biletlerim listesi ve detay ekranı için birleştirilmiş bilet görünüm modeli."""

    ticket: Ticket
    event_title: str
    event_category: str
    event_start_time: str
    venue_name: str
    status_label: str
    price: float
    is_active: bool
    can_cancel: bool


@dataclass
class CancelTicketResult:
    """Bilet iptal işlemi sonucu."""

    success: bool
    message: str
    ticket_id: int
    refund_percentage: int = 0
    refund_amount: float = 0.0
    new_status: str = ""


def _ensure_utc(dt: Optional[datetime] = None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def calculate_refund_percentage(
    event_start_time: str,
    now: Optional[datetime] = None,
) -> int:
    """BR-4.4: 7+ gün %100, 2-6 gün %50, 48 saatten az %0 iade oranı döndürür."""
    start_dt = parse_iso_datetime(event_start_time)
    if start_dt == datetime.max.replace(tzinfo=timezone.utc):
        return 0
    current = _ensure_utc(now)
    remaining = start_dt - current
    if remaining >= timedelta(days=REFUND_7DAYS_THRESHOLD):
        return 100
    if remaining >= timedelta(days=REFUND_2_6DAYS_THRESHOLD):
        return 50
    return 0


class MyTicketsService:
    """Backend API (/api/tickets) ve birim testler için yerel JSON destekli Biletlerim servisi."""

    def __init__(
        self,
        api_dir: Optional[Path] = None,
        api_client: Optional[BackendApiClient] = None,
    ) -> None:
        base_dir = Path(api_dir) if api_dir else DEFAULT_API_DIR
        self.tickets_json_path = base_dir / "tickets.json"
        self.events_json_path = base_dir / "events.json"
        self.venues_json_path = base_dir / "venues.json"
        self.api_client = resolve_optional_api_client(
            api_client=api_client,
            has_custom_local_path=api_dir is not None,
        )
        self._status_overrides: Dict[int, str] = {}

    def _read_json_list(self, path: Path) -> List[Dict[str, Any]]:
        if not path.exists():
            return []
        try:
            with path.open("r", encoding="utf-8") as file:
                data = json.load(file)
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _write_json_list(self, path: Path, payload: List[Dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)

    def _load_events_map(self) -> Dict[int, Dict[str, Any]]:
        return {
            int(item["id"]): item
            for item in self._read_json_list(self.events_json_path)
            if isinstance(item, dict) and "id" in item
        }

    def _load_venues_map(self) -> Dict[int, Dict[str, Any]]:
        return {
            int(item["id"]): item
            for item in self._read_json_list(self.venues_json_path)
            if isinstance(item, dict) and "id" in item
        }

    def _build_display_item(
        self,
        ticket: Ticket,
        events_map: Dict[int, Dict[str, Any]],
        venues_map: Dict[int, Dict[str, Any]],
    ) -> TicketDisplayItem:
        effective_status = self._status_overrides.get(ticket.id, ticket.status)
        if effective_status != ticket.status:
            ticket.status = effective_status

        event_raw = events_map.get(ticket.event_id, {})
        venue_id = int(event_raw.get("venue_id", 0)) if event_raw else 0
        venue_raw = venues_map.get(venue_id, {})

        is_active = ticket.status in ACTIVE_STATUSES
        can_cancel = ticket.status in ACTIVE_STATUSES
        status_label = TICKET_STATUSES.get(ticket.status, ticket.status.capitalize())

        return TicketDisplayItem(
            ticket=ticket,
            event_title=str(event_raw.get("title", f"Etkinlik #{ticket.event_id}")),
            event_category=str(event_raw.get("category", "Genel")),
            event_start_time=str(event_raw.get("start_time", "")),
            venue_name=str(venue_raw.get("name", "Belirtilmedi")),
            status_label=status_label,
            price=float(event_raw.get("price", 0.0)) if event_raw else 0.0,
            is_active=is_active,
            can_cancel=can_cancel,
        )

    def _build_remote_display_item(self, item: Dict[str, Any]) -> TicketDisplayItem:
        ticket = dict_to_ticket(item)
        is_active = ticket.status in ACTIVE_STATUSES
        can_cancel = ticket.status in ACTIVE_STATUSES
        status_label = TICKET_STATUSES.get(ticket.status, ticket.status.capitalize())
        return TicketDisplayItem(
            ticket=ticket,
            event_title=str(item.get("event_title") or f"Etkinlik #{ticket.event_id}"),
            event_category=str(item.get("event_category") or "Genel"),
            event_start_time=str(item.get("event_start_time") or ""),
            venue_name=str(item.get("venue_name") or "Belirtilmedi"),
            status_label=status_label,
            price=float(item.get("price") or 0.0),
            is_active=is_active,
            can_cancel=can_cancel,
        )

    def get_user_tickets(self, user_id: Optional[int] = None) -> Dict[str, List[TicketDisplayItem]]:
        """Kullanıcının biletlerini 'active' ve 'past' (geçmiş/iptal) olarak gruplar."""
        if self.api_client is not None:
            resp = self.api_client.get("/api/tickets")
            if (
                resp.ok
                and isinstance(resp.data, dict)
                and isinstance(resp.data.get("tickets"), list)
            ):
                active_items: List[TicketDisplayItem] = []
                past_items: List[TicketDisplayItem] = []
                for item in resp.data["tickets"]:
                    if not isinstance(item, dict) or "id" not in item:
                        continue
                    try:
                        display_item = self._build_remote_display_item(item)
                    except (KeyError, TypeError, ValueError):
                        continue
                    if display_item.is_active:
                        active_items.append(display_item)
                    else:
                        past_items.append(display_item)
                return {"active": active_items, "past": past_items}
            if self.api_client.strict or not resp.fallback_needed:
                return {"active": [], "past": []}

        raw_tickets = self._read_json_list(self.tickets_json_path)
        events_map = self._load_events_map()
        venues_map = self._load_venues_map()

        active_items: List[TicketDisplayItem] = []
        past_items: List[TicketDisplayItem] = []

        for item in raw_tickets:
            if not isinstance(item, dict) or "id" not in item:
                continue
            try:
                ticket = dict_to_ticket(item)
            except (KeyError, TypeError, ValueError):
                continue

            if user_id is not None and ticket.user_id != int(user_id):
                continue

            display_item = self._build_display_item(ticket, events_map, venues_map)
            if display_item.is_active:
                active_items.append(display_item)
            else:
                past_items.append(display_item)

        return {"active": active_items, "past": past_items}

    def get_ticket_detail(
        self,
        ticket_id: int,
        user_id: Optional[int] = None,
    ) -> Optional[TicketDisplayItem]:
        """Tekil bilet detayını (etkinlik, mekan, QR kod ve iptal durumu) döndürür."""
        grouped = self.get_user_tickets(user_id=user_id)
        for item in [*grouped["active"], *grouped["past"]]:
            if item.ticket.id == int(ticket_id):
                return item
        return None

    def cancel_ticket(
        self,
        ticket_id: int,
        user_id: Optional[int] = None,
        now: Optional[datetime] = None,
        persist: bool = True,
    ) -> CancelTicketResult:
        """Bileti iptal eder, BR-4.4 iade oranını hesaplar ve mock JSON'ı günceller."""
        detail = self.get_ticket_detail(ticket_id=ticket_id, user_id=user_id)
        if detail is None:
            return CancelTicketResult(
                success=False,
                message="Bilet bulunamadı.",
                ticket_id=ticket_id,
            )

        if not detail.can_cancel:
            return CancelTicketResult(
                success=False,
                message="Bu bilet artık iptal edilemez.",
                ticket_id=ticket_id,
                new_status=detail.ticket.status,
            )

        refund_pct = calculate_refund_percentage(detail.event_start_time, now=now)
        refund_amount = round(detail.price * (refund_pct / 100.0), 2)
        new_status = "cancelled"

        if self.api_client is not None:
            resp = self.api_client.post(f"/api/tickets/{int(ticket_id)}/cancel")
            if resp.ok and isinstance(resp.data, dict) and resp.data.get("success") is not False:
                if refund_pct > 0 and detail.price > 0:
                    msg = (
                        f"Biletiniz iptal edildi. %{refund_pct} "
                        f"({refund_amount:.2f} TL) iade uygulanacaktır."
                    )
                else:
                    msg = str(resp.data.get("message") or "Biletiniz iptal edildi.")
                return CancelTicketResult(
                    success=True,
                    message=msg,
                    ticket_id=int(ticket_id),
                    refund_percentage=refund_pct,
                    refund_amount=refund_amount,
                    new_status=new_status,
                )
            if self.api_client.strict or not resp.fallback_needed:
                return CancelTicketResult(
                    success=False,
                    message=resp.error or "Bilet iptal edilemedi.",
                    ticket_id=int(ticket_id),
                    new_status=detail.ticket.status,
                )

        self._status_overrides[int(ticket_id)] = new_status
        if persist:
            raw_tickets = self._read_json_list(self.tickets_json_path)
            for item in raw_tickets:
                if isinstance(item, dict) and int(item.get("id", -1)) == int(ticket_id):
                    item["status"] = new_status
                    break
            self._write_json_list(self.tickets_json_path, raw_tickets)

        if refund_pct > 0 and detail.price > 0:
            msg = (
                f"Biletiniz iptal edildi. %{refund_pct} "
                f"({refund_amount:.2f} TL) iade uygulanacaktır."
            )
        else:
            msg = "Biletiniz iptal edildi."

        return CancelTicketResult(
            success=True,
            message=msg,
            ticket_id=int(ticket_id),
            refund_percentage=refund_pct,
            refund_amount=refund_amount,
            new_status=new_status,
        )
