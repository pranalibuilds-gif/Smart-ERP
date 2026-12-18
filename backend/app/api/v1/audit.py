from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.exceptions import BusinessRuleError
from app.models.audit import AuditLog
from app.models.company import Company
from app.schemas.members import AuditLogResponse


router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


@router.get("", response_model=list[AuditLogResponse])
def list_audit_logs(
    action: str | None = None,
    entity_type: str | None = None,
    user_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    company: Company = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
) -> list[AuditLog]:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise BusinessRuleError("date_from must be on or before date_to")

    query = select(AuditLog).where(AuditLog.company_id == company.id)
    if action is not None:
        query = query.where(AuditLog.action == action)
    if entity_type is not None:
        query = query.where(AuditLog.entity_type == entity_type)
    if user_id is not None:
        query = query.where(AuditLog.user_id == user_id)
    if date_from is not None:
        query = query.where(
            AuditLog.created_at
            >= datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        )
    if date_to is not None:
        query = query.where(
            AuditLog.created_at
            <= datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        )
    return list(
        db.scalars(
            query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)
        )
    )
