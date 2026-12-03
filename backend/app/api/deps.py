from uuid import UUID

import jwt
from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
)
from app.core.security import decode_access_token
from app.models.company import Company
from app.models.user import User, UserRole
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise AuthenticationError("Not authenticated")

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise AuthenticationError("Invalid or expired access token")

    user = db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise AuthenticationError("User is inactive or not found")
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.ADMIN:
        raise AuthorizationError("Admin role required")
    return current_user


def get_current_company(
    x_company_id: str | None = Header(default=None, alias="X-Company-ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Company:
    if x_company_id is None:
        raise NotFoundError("X-Company-ID header is required")
    try:
        company_id = UUID(x_company_id)
    except ValueError:
        raise NotFoundError("X-Company-ID must be a valid UUID")

    company = db.scalar(
        select(Company).where(
            Company.id == company_id,
            Company.is_active.is_(True),
        )
    )
    if company is None:
        raise NotFoundError("Company not found")
    if company.owner_id != current_user.id:
        raise AuthorizationError("You do not have access to this company")
    return company
