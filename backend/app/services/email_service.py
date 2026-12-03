import logging
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.models.voucher import VoucherType


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailDeliveryResult:
    status: str
    detail: str


class EmailService(Protocol):
    def send_invoice_email(
        self,
        *,
        recipient_email: str,
        voucher_id: UUID,
        voucher_number: str,
        voucher_type: VoucherType,
        pdf_bytes: bytes,
    ) -> EmailDeliveryResult: ...


class NoOpEmailService:
    def send_invoice_email(
        self,
        *,
        recipient_email: str,
        voucher_id: UUID,
        voucher_number: str,
        voucher_type: VoucherType,
        pdf_bytes: bytes,
    ) -> EmailDeliveryResult:
        logger.info(
            "Invoice email sending is disabled",
            extra={
                "invoice_email": {
                    "recipient_email": recipient_email,
                    "voucher_id": str(voucher_id),
                    "voucher_number": voucher_number,
                    "voucher_type": voucher_type.value,
                    "attachment_size": len(pdf_bytes),
                }
            },
        )
        return EmailDeliveryResult(
            status="queued_disabled",
            detail="Email delivery is disabled; no message was sent.",
        )


class MockEmailService:
    def __init__(self) -> None:
        self.sent_invoices: list[dict] = []

    def send_invoice_email(
        self,
        *,
        recipient_email: str,
        voucher_id: UUID,
        voucher_number: str,
        voucher_type: VoucherType,
        pdf_bytes: bytes,
    ) -> EmailDeliveryResult:
        self.sent_invoices.append(
            {
                "recipient_email": recipient_email,
                "voucher_id": voucher_id,
                "voucher_number": voucher_number,
                "voucher_type": voucher_type,
                "pdf_bytes": pdf_bytes,
            }
        )
        return EmailDeliveryResult(
            status="queued_mock",
            detail="Invoice was accepted by the mock email service.",
        )


default_email_service = NoOpEmailService()


def get_email_service() -> EmailService:
    return default_email_service
