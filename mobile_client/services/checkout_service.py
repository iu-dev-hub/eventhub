"""Ticket category selection, instant pricing, and mock payment checkout service (TG-239).

Bu modül Flet içe aktarmaz; böylece bilet türü/adet seçimi, anlık tutar hesaplama,
kart doğrulaması (BR-4.3) ve mock JSON stok/bilet güncelleme işlemleri CI'da
Flet kurulu olmadan doğrudan test edilebilir (mobile_client/README.md).
"""

import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from mobile_client.core.constants import MAX_TICKETS_PER_EVENT, VALID_CARD_LENGTH
from mobile_client.core.routes import ROUTE_PAYMENT_SUCCESS
from mobile_client.models.event import Event
from mobile_client.services.api_client import BackendApiClient, resolve_optional_api_client
from mobile_client.services.event_service import DEFAULT_API_DIR
from mobile_client.services.participation_service import (
    ParticipationService,
    calculate_price_summary,
)

VIP_PRICE_MULTIPLIER = 1.5


@dataclass
class TicketCategoryOption:
    """Etkinlik için dinamik okunan bilet kategorisi ve fiyatı."""

    code: str
    name: str
    unit_price: float
    description: str = ""


@dataclass
class CheckoutSummary:
    """Seçilen kategori ve adede göre anlık hesaplanan ödeme özeti."""

    category_code: str
    category_name: str
    quantity: int
    unit_price: float
    base_total: float
    discount_amount: float
    final_total: float
    is_early_bird: bool = False
    is_student: bool = False
    is_free: bool = False


@dataclass
class CheckoutResult:
    """Ödeme onaylama ve mock veri güncelleme sonucu."""

    success: bool
    message: str
    error_code: str = ""
    event_title: str = ""
    category_name: str = ""
    quantity: int = 0
    total_paid: float = 0.0
    seat_codes: List[str] = field(default_factory=list)
    qr_codes: List[str] = field(default_factory=list)
    redirect_route: Optional[str] = None


def validate_card_details(
    card_holder: str,
    card_number: str,
    expiry: str,
    cvv: str,
) -> Tuple[bool, str]:
    """BR-4.3'e göre kart bilgilerini doğrular (16 hane, 0000 test kartı reddi)."""
    if not isinstance(card_holder, str) or not card_holder.strip():
        return False, "Kart üzerindeki ad soyad alanı boş bırakılamaz."

    digits = "".join(ch for ch in str(card_number or "") if ch.isdigit())
    raw_cleaned = str(card_number or "").replace(" ", "").replace("-", "")
    if not raw_cleaned.isdigit() or len(digits) != VALID_CARD_LENGTH:
        return False, f"Kart numarası {VALID_CARD_LENGTH} haneli olmalıdır."

    if digits.endswith("0000"):
        return False, "Bakiye yetersiz (test kartı reddedildi)."

    exp_clean = str(expiry or "").strip()
    if "/" not in exp_clean or len(exp_clean) != 5:
        return False, "Son kullanma tarihi AA/YY formatında olmalıdır."
    month_str, year_str = exp_clean.split("/", 1)
    if not (month_str.isdigit() and year_str.isdigit()):
        return False, "Geçersiz son kullanma tarihi."
    month = int(month_str)
    if month < 1 or month > 12:
        return False, "Son kullanma ayı 01 ile 12 arasında olmalıdır."

    cvv_clean = str(cvv or "").strip()
    if not cvv_clean.isdigit() or len(cvv_clean) != 3:
        return False, "CVV kodu 3 haneli olmalıdır."

    return True, ""


class CheckoutService:
    """Mock JSON'dan bilet türlerini okuyan ve ödeme sonrası verileri güncelleyen servis."""

    def __init__(
        self,
        api_dir: Optional[Path] = None,
        participation_service: Optional[ParticipationService] = None,
        api_client: Optional[BackendApiClient] = None,
    ) -> None:
        self.api_client = resolve_optional_api_client(
            api_client=api_client,
            has_custom_local_path=api_dir is not None,
        )
        base_dir = Path(api_dir) if api_dir else DEFAULT_API_DIR
        self.api_dir = base_dir
        self.events_json_path = base_dir / "events.json"
        self.seats_json_path = base_dir / "seats.json"
        self.tickets_json_path = base_dir / "tickets.json"
        self.payments_json_path = base_dir / "payments.json"
        self.ticket_types_json_path = base_dir / "ticket_types.json"
        self.participation_service = participation_service or ParticipationService(
            api_dir=base_dir,
            api_client=self.api_client,
        )
        self.last_fallback_message: str = ""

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

    def get_ticket_categories(self, event_id: int) -> List[TicketCategoryOption]:
        """Sunucu etkinliğinden (veya birim testte JSON'dan) bilet türlerini dinamik üretir."""
        raw_event: Optional[Dict[str, Any]] = None
        if self.api_client is not None:
            ev_obj = self.participation_service.event_service.get_event_by_id(int(event_id))
            if ev_obj is not None:
                raw_event = {"id": ev_obj.id, "price": ev_obj.price}
            elif self.api_client.strict:
                return []

        if raw_event is None:
            raw_events = self._read_json_list(self.events_json_path)
            raw_event = next(
                (
                    item
                    for item in raw_events
                    if isinstance(item, dict) and int(item.get("id", -1)) == int(event_id)
                ),
                None,
            )
        if raw_event is None:
            return []

        # 1) Etkinlik kaydı içinde ticket_types listesi varsa doğrudan onu kullan
        inline_types = raw_event.get("ticket_types")
        if isinstance(inline_types, list) and inline_types:
            return [
                TicketCategoryOption(
                    code=str(t.get("code", f"type_{idx}")),
                    name=str(t.get("name", "Standart")),
                    unit_price=float(t.get("price", 0.0)),
                    description=str(t.get("description", "")),
                )
                for idx, t in enumerate(inline_types)
                if isinstance(t, dict)
            ]

        # 2) Ayrı ticket_types.json dosyasında bu etkinliğe ait kayıt varsa onu kullan
        file_types = [
            t
            for t in self._read_json_list(self.ticket_types_json_path)
            if isinstance(t, dict) and int(t.get("event_id", -1)) == int(event_id)
        ]
        if file_types:
            return [
                TicketCategoryOption(
                    code=str(t.get("code", f"type_{idx}")),
                    name=str(t.get("name", "Standart")),
                    unit_price=float(t.get("price", 0.0)),
                    description=str(t.get("description", "")),
                )
                for idx, t in enumerate(file_types)
            ]

        # 3) events.json'daki temel fiyattan dinamik kategoriler türet
        base_price = max(0.0, float(raw_event.get("price", 0.0)))
        if base_price == 0.0:
            return [
                TicketCategoryOption(
                    code="free",
                    name="Ücretsiz Katılım",
                    unit_price=0.0,
                    description="Ücretsiz etkinlik bileti (BR-4.6)",
                )
            ]

        vip_price = round(base_price * VIP_PRICE_MULTIPLIER, 2)
        return [
            TicketCategoryOption(
                code="standard",
                name="Standart",
                unit_price=base_price,
                description="Standart katılımcı bileti",
            ),
            TicketCategoryOption(
                code="vip",
                name="VIP",
                unit_price=vip_price,
                description="Öncelikli giriş ve ön sıra koltuk ayrıcalığı",
            ),
        ]

    def calculate_summary(
        self,
        event_id: int,
        category_code: str,
        quantity: int,
        is_student: bool = False,
        now: Optional[datetime] = None,
    ) -> Optional[CheckoutSummary]:
        """Seçilen kategori ve adede göre toplam tutarı anlık hesaplar."""
        detail = self.participation_service.get_event_detail(event_id, now=now)
        if detail is None:
            return None

        categories = self.get_ticket_categories(event_id)
        if not categories:
            return None

        selected_cat = next(
            (c for c in categories if c.code == category_code),
            categories[0],
        )
        safe_qty = max(1, min(int(quantity), MAX_TICKETS_PER_EVENT))
        temp_event = Event(
            id=detail.event.id,
            title=detail.event.title,
            category=detail.event.category,
            venue_id=detail.event.venue_id,
            start_time=detail.event.start_time,
            end_time=detail.event.end_time,
            capacity=detail.event.capacity,
            price=selected_cat.unit_price,
            status=detail.event.status,
            organizer_id=detail.event.organizer_id,
        )
        pricing = calculate_price_summary(
            temp_event,
            seat_count=safe_qty,
            is_student=is_student,
            now=now,
        )
        return CheckoutSummary(
            category_code=selected_cat.code,
            category_name=selected_cat.name,
            quantity=safe_qty,
            unit_price=selected_cat.unit_price,
            base_total=pricing["base_total"],
            discount_amount=pricing["discount_amount"],
            final_total=pricing["final_total"],
            is_early_bird=pricing["is_early_bird"],
            is_student=pricing["is_student"],
            is_free=pricing["is_free"],
        )

    def complete_checkout(
        self,
        event_id: int,
        category_code: str,
        quantity: int,
        seat_codes: Optional[List[str]] = None,
        user_id: Optional[int] = None,
        is_student: bool = False,
        card_holder: str = "",
        card_number: str = "",
        expiry: str = "",
        cvv: str = "",
        now: Optional[datetime] = None,
        persist: bool = True,
    ) -> CheckoutResult:
        """Ödeme onaylandığında kuralları doğrular ve mock bilet/koltuk/ödeme verisini günceller."""
        detail = self.participation_service.get_event_detail(event_id, now=now)
        if detail is None:
            return CheckoutResult(
                success=False,
                message="Etkinlik bulunamadı.",
                error_code="EVENT_NOT_FOUND",
            )

        if detail.event.status != "published":
            return CheckoutResult(
                success=False,
                message="Bu etkinlik satışa açık değil.",
                error_code="EVENT_NOT_PUBLISHED",
            )

        if detail.is_sales_closed:
            return CheckoutResult(
                success=False,
                message="Bilet satışı etkinlik başlangıcından 1 saat önce kapanmıştır.",
                error_code="SALES_CLOSED",
            )

        if detail.is_full:
            return CheckoutResult(
                success=False,
                message="Kontenjan dolu.",
                error_code="CAPACITY_FULL",
            )

        requested_qty = int(quantity)
        if requested_qty < 1:
            return CheckoutResult(
                success=False,
                message="En az 1 bilet seçmelisiniz.",
                error_code="INVALID_QUANTITY",
            )

        effective_uid = int(user_id) if user_id is not None else 1
        existing_count = self.participation_service.get_user_active_ticket_count(
            event_id,
            effective_uid,
        )
        if (
            requested_qty > MAX_TICKETS_PER_EVENT
            or (existing_count + requested_qty) > MAX_TICKETS_PER_EVENT
        ):
            return CheckoutResult(
                success=False,
                message=f"Bir etkinlik için en fazla {MAX_TICKETS_PER_EVENT} bilet alabilirsiniz.",
                error_code="MAX_TICKETS_EXCEEDED",
            )

        if requested_qty > detail.remaining_capacity:
            return CheckoutResult(
                success=False,
                message="Seçilen bilet adedi kalan kontenjanı aşıyor.",
                error_code="INSUFFICIENT_CAPACITY",
            )

        summary = self.calculate_summary(
            event_id=event_id,
            category_code=category_code,
            quantity=requested_qty,
            is_student=is_student,
            now=now,
        )
        assert summary is not None

        if not summary.is_free and summary.final_total > 0:
            card_ok, card_err = validate_card_details(
                card_holder=card_holder,
                card_number=card_number,
                expiry=expiry,
                cvv=cvv,
            )
            if not card_ok:
                return CheckoutResult(
                    success=False,
                    message=card_err,
                    error_code="INVALID_CARD",
                )

        current = (
            now.astimezone(timezone.utc)
            if now and now.tzinfo
            else (now.replace(tzinfo=timezone.utc) if now else datetime.now(timezone.utc))
        )
        created_at_str = current.strftime("%Y-%m-%dT%H:%M:%SZ")
        chosen_seats = [str(s).strip() for s in (seat_codes or []) if str(s).strip()][
            :requested_qty
        ]

        self.last_fallback_message = ""
        if self.api_client is not None and (summary.is_free or summary.final_total == 0):
            free_resp = self.api_client.post(
                "/api/tickets/free",
                json_body={"event_id": int(event_id), "quantity": requested_qty},
            )
            if free_resp.ok and isinstance(free_resp.data, dict):
                remote_qrs = free_resp.data.get("qr_codes") or []
                return CheckoutResult(
                    success=True,
                    message=str(free_resp.data.get("message") or "Ücretsiz biletiniz oluşturuldu."),
                    event_title=detail.event.title,
                    category_name=summary.category_name,
                    quantity=requested_qty,
                    total_paid=0.0,
                    seat_codes=chosen_seats,
                    qr_codes=[str(q) for q in remote_qrs],
                    redirect_route=ROUTE_PAYMENT_SUCCESS,
                )
            if self.api_client.strict or not free_resp.fallback_needed:
                return CheckoutResult(
                    success=False,
                    message=free_resp.error or "Ücretsiz bilet oluşturulamadı.",
                    error_code="PAYMENT_FAILED",
                )
            self.last_fallback_message = free_resp.error

        if self.api_client is not None and not summary.is_free and summary.final_total > 0:
            pay_resp = self.api_client.post(
                "/api/payment/pay",
                json_body={
                    "cardNumber": "".join(ch for ch in str(card_number or "") if ch.isdigit()),
                    "amount": summary.final_total,
                    "seats": chosen_seats,
                    "eventId": int(event_id),
                    "userId": effective_uid,
                    "idempotencyKey": f"mob-{event_id}-{effective_uid}-{secrets.token_hex(4)}",
                },
            )
            if pay_resp.ok and isinstance(pay_resp.data, dict):
                if pay_resp.data.get("success") is False:
                    return CheckoutResult(
                        success=False,
                        message=str(pay_resp.data.get("message") or "Ödeme onaylanmadı."),
                        error_code="PAYMENT_FAILED",
                    )
                remote_qrs = pay_resp.data.get("qr_codes")
                if not isinstance(remote_qrs, list) or not remote_qrs:
                    single_qr = pay_resp.data.get("qr_code") or pay_resp.data.get("ticketCode")
                    if isinstance(single_qr, str) and single_qr:
                        remote_qrs = (
                            [single_qr]
                            if requested_qty == 1
                            else [f"{single_qr}-{idx + 1}" for idx in range(requested_qty)]
                        )
                    else:
                        remote_qrs = [
                            f"QR-{event_id}-{idx + 1}-{secrets.token_hex(3).upper()}"
                            for idx in range(requested_qty)
                        ]
                return CheckoutResult(
                    success=True,
                    message=str(
                        pay_resp.data.get("message") or "Satın alma işleminiz başarıyla tamamlandı."
                    ),
                    event_title=detail.event.title,
                    category_name=summary.category_name,
                    quantity=requested_qty,
                    total_paid=summary.final_total,
                    seat_codes=chosen_seats,
                    qr_codes=[str(q) for q in remote_qrs],
                    redirect_route=ROUTE_PAYMENT_SUCCESS,
                )
            if self.api_client.strict or not pay_resp.fallback_needed:
                return CheckoutResult(
                    success=False,
                    message=pay_resp.error or "Ödeme işlemi reddedildi.",
                    error_code="PAYMENT_FAILED",
                )
            self.last_fallback_message = pay_resp.error

        # Bilet kayıtlarını oluştur (BR-3.6: benzersiz QR kod)
        tickets_data = self._read_json_list(self.tickets_json_path)
        next_ticket_id = (
            max([int(t.get("id", 0)) for t in tickets_data if isinstance(t, dict)] + [0]) + 1
        )
        qr_codes: List[str] = []
        for idx in range(requested_qty):
            qr = f"QR-{event_id}-{next_ticket_id + idx}-{secrets.token_hex(3).upper()}"
            qr_codes.append(qr)
            tickets_data.append(
                {
                    "id": next_ticket_id + idx,
                    "event_id": int(event_id),
                    "user_id": effective_uid,
                    "status": "paid",
                    "category": summary.category_name,
                    "qr_code": qr,
                    "created_at": created_at_str,
                }
            )

        if persist:
            self._write_json_list(self.tickets_json_path, tickets_data)

            # Seçili koltukları 'sold' durumuna çek
            if chosen_seats:
                seats_data = self._read_json_list(self.seats_json_path)
                for seat in seats_data:
                    if (
                        isinstance(seat, dict)
                        and int(seat.get("event_id", -1)) == int(event_id)
                        and str(seat.get("seat_code", "")).strip() in chosen_seats
                    ):
                        seat["status"] = "sold"
                        seat["locked_until"] = None
                self._write_json_list(self.seats_json_path, seats_data)

            # Ödeme kaydını payments.json'a ekle
            payments_data = self._read_json_list(self.payments_json_path)
            next_payment_id = (
                max([int(p.get("id", 0)) for p in payments_data if isinstance(p, dict)] + [0]) + 1
            )
            digits = "".join(ch for ch in str(card_number or "") if ch.isdigit())
            payments_data.append(
                {
                    "id": next_payment_id,
                    "amount": summary.final_total,
                    "card_last4": None if summary.is_free else digits[-4:],
                    "success": 1,
                    "message": "Ücretsiz etkinlik" if summary.is_free else "Ödeme başarılı",
                    "seats": json.dumps(chosen_seats),
                    "created_at": created_at_str,
                }
            )
            self._write_json_list(self.payments_json_path, payments_data)

        return CheckoutResult(
            success=True,
            message="Satın alma işleminiz başarıyla tamamlandı.",
            event_title=detail.event.title,
            category_name=summary.category_name,
            quantity=requested_qty,
            total_paid=summary.final_total,
            seat_codes=chosen_seats,
            qr_codes=qr_codes,
            redirect_route=ROUTE_PAYMENT_SUCCESS,
        )
