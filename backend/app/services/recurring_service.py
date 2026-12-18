import calendar
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
)
from app.models.company import Company
from app.models.recurring import (
    RecurringFrequency,
    RecurringStatus,
    RecurringTemplate,
)
from app.models.user import User
from app.models.voucher import VoucherType
from app.schemas.recurring import (
    RecurringTemplateCreate,
    RecurringTemplateUpdate,
    RecurringVoucherPayload,
)
from app.schemas.vouchers import AccountingVoucherCreate
from app.services import voucher_service


def _advance_date(current: date, frequency: RecurringFrequency) -> date:
    if frequency == RecurringFrequency.WEEKLY:
        return current + timedelta(days=7)

    months = {
        RecurringFrequency.MONTHLY: 1,
        RecurringFrequency.QUARTERLY: 3,
        RecurringFrequency.YEARLY: 12,
    }.get(frequency)
    if months is None:
        raise BusinessRuleError("Unsupported recurring frequency")

    month_index = current.year * 12 + current.month - 1 + months
    year, month_zero_based = divmod(month_index, 12)
    month = month_zero_based + 1
    day = min(current.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _lock_company(db: Session, company_id: UUID) -> Company:
    company = db.scalar(
        select(Company)
        .where(Company.id == company_id, Company.is_active.is_(True))
        .with_for_update()
    )
    if company is None:
        raise NotFoundError("Active company not found")
    return company


def _get_template(
    db: Session,
    company_id: UUID,
    template_id: UUID,
    *,
    for_update: bool = False,
) -> RecurringTemplate:
    query = select(RecurringTemplate).where(
        RecurringTemplate.id == template_id,
        RecurringTemplate.company_id == company_id,
    )
    if for_update:
        query = query.with_for_update()
    template = db.scalar(query)
    if template is None:
        raise NotFoundError("Recurring template not found")
    return template


def _payload_model(payload: dict) -> RecurringVoucherPayload:
    return RecurringVoucherPayload.model_validate(payload)


def _accounting_payload(
    payload: RecurringVoucherPayload, voucher_date: date
) -> AccountingVoucherCreate:
    return AccountingVoucherCreate(
        voucher_type=payload.voucher_type,
        voucher_date=voucher_date,
        narration=payload.narration,
        entries=payload.entries,
    )


def _validate_payload(
    db: Session,
    company_id: UUID,
    payload: RecurringVoucherPayload,
    validation_date: date,
) -> None:
    voucher_payload = _accounting_payload(payload, validation_date)
    voucher_service.validate_accounting_voucher_payload(
        db, company_id=company_id, payload=voucher_payload
    )


def _handle_integrity_error(error: IntegrityError) -> ConflictError | None:
    constraint_name = getattr(
        getattr(error.orig, "diag", None), "constraint_name", ""
    )
    if constraint_name == "uq_recurring_template_company_name":
        return ConflictError("A recurring template with this name already exists")
    return None


def create_template(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    payload: RecurringTemplateCreate,
) -> RecurringTemplate:
    try:
        _lock_company(db, company_id)
        template_payload = payload.payload
        _validate_payload(
            db, company_id, template_payload, validation_date=payload.start_date
        )
        template = RecurringTemplate(
            company_id=company_id,
            name=payload.name,
            voucher_type=template_payload.voucher_type,
            frequency=payload.frequency,
            start_date=payload.start_date,
            next_run_date=payload.start_date,
            end_date=payload.end_date,
            status=RecurringStatus.ACTIVE,
            payload=template_payload.model_dump(mode="json"),
            created_by=user_id,
        )
        db.add(template)
        db.flush()
        db.commit()
        return template
    except IntegrityError as error:
        db.rollback()
        mapped_error = _handle_integrity_error(error)
        if mapped_error is not None:
            raise mapped_error from error
        raise
    except Exception:
        db.rollback()
        raise


def list_templates(
    db: Session,
    company_id: UUID,
    *,
    status: RecurringStatus | None = None,
    due_only: bool = False,
    as_of_date: date | None = None,
) -> list[RecurringTemplate]:
    query = select(RecurringTemplate).where(
        RecurringTemplate.company_id == company_id
    )
    if status is not None:
        query = query.where(RecurringTemplate.status == status)
    if due_only:
        query = query.where(
            RecurringTemplate.status == RecurringStatus.ACTIVE,
            RecurringTemplate.next_run_date <= (as_of_date or date.today()),
        )
    return list(
        db.scalars(
            query.order_by(
                RecurringTemplate.next_run_date,
                RecurringTemplate.created_at,
            )
        )
    )


def get_template(
    db: Session, company_id: UUID, template_id: UUID
) -> RecurringTemplate:
    return _get_template(db, company_id, template_id)


def update_template(
    db: Session,
    *,
    company_id: UUID,
    template_id: UUID,
    payload: RecurringTemplateUpdate,
) -> RecurringTemplate:
    try:
        template = _get_template(db, company_id, template_id, for_update=True)
        changes = payload.model_dump(exclude_unset=True)
        if not changes:
            raise BusinessRuleError("At least one template field must be provided")
        if template.status == RecurringStatus.COMPLETED and changes.get(
            "status", RecurringStatus.COMPLETED
        ) != RecurringStatus.COMPLETED:
            raise BusinessRuleError("Completed recurring templates cannot be resumed")

        updated_payload = changes.get("payload")
        if updated_payload is not None:
            if not isinstance(updated_payload, RecurringVoucherPayload):
                updated_payload = RecurringVoucherPayload.model_validate(updated_payload)
            _validate_payload(
                db,
                company_id,
                updated_payload,
                validation_date=template.next_run_date,
            )
            template.payload = updated_payload.model_dump(mode="json")
            template.voucher_type = updated_payload.voucher_type

        if "name" in changes:
            template.name = changes["name"]
        if "frequency" in changes:
            template.frequency = changes["frequency"]
        if "end_date" in changes:
            template.end_date = changes["end_date"]

        requested_status = changes.get("status")
        if requested_status == RecurringStatus.COMPLETED:
            raise BusinessRuleError("Recurring templates are completed by the run process")
        if requested_status is not None:
            template.status = requested_status

        if (
            template.end_date is not None
            and template.next_run_date > template.end_date
        ):
            template.status = RecurringStatus.COMPLETED

        db.flush()
        db.commit()
        return template
    except IntegrityError as error:
        db.rollback()
        mapped_error = _handle_integrity_error(error)
        if mapped_error is not None:
            raise mapped_error from error
        raise
    except Exception:
        db.rollback()
        raise


def _post_and_advance(
    db: Session,
    *,
    company: Company,
    template: RecurringTemplate,
    user_id: UUID,
    as_of_date: date,
) -> dict:
    if template.status != RecurringStatus.ACTIVE:
        raise BusinessRuleError("Only active recurring templates can be run")
    posted_date = template.next_run_date
    if posted_date > as_of_date:
        raise BusinessRuleError("Recurring template is not due yet")
    if not company.fy_start <= posted_date <= company.fy_end:
        raise BusinessRuleError(
            "Recurring voucher date is outside the company's financial year"
        )

    recurring_payload = _payload_model(template.payload)
    voucher_payload = _accounting_payload(recurring_payload, posted_date)
    voucher = voucher_service.post_accounting_voucher(
        db,
        company_id=company.id,
        user_id=user_id,
        payload=voucher_payload,
        commit=False,
    )
    template.last_run_date = posted_date
    template.last_voucher_id = voucher["id"]
    template.next_run_date = _advance_date(
        template.next_run_date, template.frequency
    )
    if (
        template.end_date is not None
        and template.next_run_date > template.end_date
    ):
        template.status = RecurringStatus.COMPLETED
    db.flush()
    return {"template": template, "voucher_id": template.last_voucher_id}


def run_template(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    template_id: UUID,
    run_date: date | None = None,
) -> dict:
    try:
        company = _lock_company(db, company_id)
        template = _get_template(db, company_id, template_id, for_update=True)
        result = _post_and_advance(
            db,
            company=company,
            template=template,
            user_id=user_id,
            as_of_date=run_date or date.today(),
        )
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def run_due_templates(
    db: Session,
    *,
    company_id: UUID,
    user_id: UUID,
    as_of_date: date | None = None,
) -> list[dict]:
    due_date = as_of_date or date.today()
    try:
        company = _lock_company(db, company_id)
        templates = list(
            db.scalars(
                select(RecurringTemplate)
                .where(
                    RecurringTemplate.company_id == company_id,
                    RecurringTemplate.status == RecurringStatus.ACTIVE,
                    RecurringTemplate.next_run_date <= due_date,
                )
                .order_by(
                    RecurringTemplate.next_run_date,
                    RecurringTemplate.created_at,
                )
                .with_for_update()
            )
        )
        results = [
            _post_and_advance(
                db,
                company=company,
                template=template,
                user_id=user_id,
                as_of_date=due_date,
            )
            for template in templates
        ]
        db.commit()
        return results
    except Exception:
        db.rollback()
        raise
