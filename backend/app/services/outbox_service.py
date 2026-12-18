import logging
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.documents.pdf_invoice import generate_invoice_pdf
from app.models.company import Company
from app.models.outbox import EmailOutbox, OutboxStatus
from app.models.voucher import Voucher


logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        body_html: str | None,
        attachment: tuple[str, bytes, str] | None = None,
    ) -> None: ...


class DisabledEmailSender:
    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        body_html: str | None,
        attachment: tuple[str, bytes, str] | None = None,
    ) -> None:
        raise RuntimeError(
            "Email delivery is disabled; configure EMAIL_BACKEND=smtp to send messages"
        )


class MockEmailSender:
    def __init__(self) -> None:
        self.sent_messages: list[dict] = []

    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        body_html: str | None,
        attachment: tuple[str, bytes, str] | None = None,
    ) -> None:
        self.sent_messages.append(
            {
                "to_email": to_email,
                "subject": subject,
                "body_text": body_text,
                "body_html": body_html,
                "attachment": attachment,
            }
        )


class SMTPEmailSender:
    def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        body_html: str | None,
        attachment: tuple[str, bytes, str] | None = None,
    ) -> None:
        if not settings.smtp_host or not settings.smtp_from_email:
            raise RuntimeError("SMTP_HOST and SMTP_FROM_EMAIL must be configured")

        message = EmailMessage()
        message["From"] = settings.smtp_from_email
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(body_text)
        if body_html is not None:
            message.add_alternative(body_html, subtype="html")
        if attachment is not None:
            filename, content, media_type = attachment
            maintype, subtype = media_type.split("/", 1)
            message.add_attachment(
                content,
                maintype=maintype,
                subtype=subtype,
                filename=filename,
            )

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as client:
            if settings.smtp_use_tls:
                client.starttls()
            if settings.smtp_user:
                client.login(settings.smtp_user, settings.smtp_password or "")
            client.send_message(message)


def get_email_sender() -> EmailSender:
    if settings.email_backend.lower() == "smtp":
        return SMTPEmailSender()
    if settings.email_backend.lower() == "mock":
        return MockEmailSender()
    if settings.email_backend.lower() in {"disabled", "noop"}:
        return DisabledEmailSender()
    raise RuntimeError(f"Unsupported EMAIL_BACKEND: {settings.email_backend}")


def enqueue_email(
    db: Session,
    *,
    company_id: UUID,
    to_email: str,
    subject: str,
    body_text: str,
    created_by: UUID,
    body_html: str | None = None,
    attachment_type: str | None = None,
    attachment_entity_id: UUID | None = None,
) -> EmailOutbox:
    if attachment_type not in {None, "sales_invoice_pdf"}:
        raise BusinessRuleError("Unsupported email attachment type")
    if (attachment_type is None) != (attachment_entity_id is None):
        raise BusinessRuleError(
            "An attachment type and entity ID must be provided together"
        )
    outbox = EmailOutbox(
        company_id=company_id,
        to_email=to_email,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        attachment_type=attachment_type,
        attachment_entity_id=attachment_entity_id,
        created_by=created_by,
    )
    db.add(outbox)
    db.flush()
    return outbox


def _render_attachment(
    db: Session, outbox: EmailOutbox
) -> tuple[str, bytes, str] | None:
    if outbox.attachment_type is None:
        return None
    if outbox.attachment_type != "sales_invoice_pdf":
        raise BusinessRuleError(
            f"Unsupported outbox attachment type: {outbox.attachment_type}"
        )
    voucher = db.scalar(
        select(Voucher).where(
            Voucher.id == outbox.attachment_entity_id,
            Voucher.company_id == outbox.company_id,
        )
    )
    company = db.get(Company, outbox.company_id)
    if voucher is None or company is None:
        raise NotFoundError("Invoice attachment entity not found")
    pdf_bytes = generate_invoice_pdf(db, company, voucher.id)
    return (f"{voucher.voucher_number}.pdf", pdf_bytes, "application/pdf")


def process_pending_emails(
    db: Session,
    *,
    limit: int = 20,
    sender: EmailSender | None = None,
) -> dict[str, int]:
    if limit < 1:
        raise ValueError("limit must be at least 1")
    email_sender = sender or get_email_sender()
    messages = list(
        db.scalars(
            select(EmailOutbox)
            .where(
                EmailOutbox.status == OutboxStatus.PENDING,
                EmailOutbox.attempts < EmailOutbox.max_attempts,
            )
            .order_by(EmailOutbox.created_at, EmailOutbox.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    processed = sent = failed = 0
    try:
        for outbox in messages:
            processed += 1
            outbox.attempts += 1
            try:
                attachment = _render_attachment(db, outbox)
                email_sender.send_email(
                    to_email=outbox.to_email,
                    subject=outbox.subject,
                    body_text=outbox.body_text,
                    body_html=outbox.body_html,
                    attachment=attachment,
                )
            except Exception as error:
                outbox.last_error = str(error)[:4000]
                if outbox.attempts >= outbox.max_attempts:
                    outbox.status = OutboxStatus.FAILED
                    failed += 1
                logger.warning(
                    "Email outbox delivery failed",
                    extra={
                        "outbox_id": str(outbox.id),
                        "attempts": outbox.attempts,
                        "error": outbox.last_error,
                    },
                )
            else:
                outbox.status = OutboxStatus.SENT
                outbox.sent_at = datetime.now(timezone.utc)
                outbox.last_error = None
                sent += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"processed": processed, "sent": sent, "failed": failed}
