"""Ödeme sağlayıcısı (Payment Gateway) adaptörü ve simülatörü (TG-148, #334).

Gerçek ödeme altyapısı (Iyzico, Stripe vb.) entegrasyonu için Provider / Adapter
tasarım deseni sunar.
"""

import uuid
from abc import ABC, abstractmethod


class PaymentGateway(ABC):
    """Harici ödeme sağlayıcıları için temel soyut sınıf."""

    @abstractmethod
    def charge(self, card_number: str, amount: float, currency: str = "TRY") -> dict:
        """Ödeme işlemini gerçekleştirir ve sağlayıcı sonucunu döner."""
        pass

    def refund(
        self,
        transaction_id: str,
        amount: float,
        currency: str = "TRY",
        idempotency_key: str | None = None,
    ) -> dict:
        """İade işlemini gerçekleştirir ve sağlayıcı sonucunu döner."""
        raise NotImplementedError("Bu ödeme sağlayıcısı iade işlemini desteklemiyor.")


class SimulatedPaymentGateway(PaymentGateway):
    """EventHub için test ve simülasyon ödeme sağlayıcısı adaptörü."""

    def charge(self, card_number: str, amount: float, currency: str = "TRY") -> dict:
        sanitized = card_number.replace(" ", "").replace("-", "").strip()

        if len(sanitized) != 16 or not sanitized.isdigit():
            return {
                "success": False,
                "error_code": "INVALID_CARD",
                "message": "Geçersiz kart",
                "transaction_id": None,
            }

        if sanitized.endswith("4242"):
            txn_id = f"TXN-{uuid.uuid4().hex[:10].upper()}"
            return {
                "success": True,
                "error_code": None,
                "message": "Ödeme başarılı",
                "transaction_id": txn_id,
                "amount": amount,
                "currency": currency,
            }

        if sanitized.endswith("0000"):
            return {
                "success": False,
                "error_code": "INSUFFICIENT_FUNDS",
                "message": "Yetersiz bakiye",
                "transaction_id": None,
            }

        return {
            "success": False,
            "error_code": "DECLINED",
            "message": "Geçersiz kart",
            "transaction_id": None,
        }

    def refund(
        self,
        transaction_id: str,
        amount: float,
        currency: str = "TRY",
        idempotency_key: str | None = None,
    ) -> dict:
        """Simüle edilmiş güvenli iade işlemi (BR-4.4, BR-4.5)."""
        if amount < 0:
            return {
                "success": False,
                "retryable": False,
                "error_code": "INVALID_AMOUNT",
                "message": "İade tutarı negatif olamaz.",
                "refund_id": None,
            }

        if not transaction_id:
            return {
                "success": False,
                "retryable": False,
                "error_code": "INVALID_TRANSACTION",
                "message": "İade için geçerli işlem referansı bulunamadı.",
                "refund_id": None,
            }

        refund_id = f"RFD-{uuid.uuid4().hex[:10].upper()}"
        return {
            "success": True,
            "retryable": False,
            "error_code": None,
            "message": "İade başarılı",
            "refund_id": refund_id,
            "transaction_id": transaction_id,
            "amount": round(float(amount), 2),
            "currency": currency,
            "idempotency_key": idempotency_key,
        }


def get_payment_gateway() -> PaymentGateway:
    """Aktif yapılandırılmış ödeme sağlayıcı adaptörünü döner."""
    return SimulatedPaymentGateway()
