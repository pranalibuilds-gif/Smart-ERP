from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.models.user import User, UserRole
from app.schemas.auth import AuthResponse, LoginRequest, RegisterRequest, UserResponse


def register_user(db: Session, payload: RegisterRequest) -> AuthResponse:
    existing = db.scalar(select(User).where(func.lower(User.email) == payload.email.lower()))
    if existing is not None:
        raise ConflictError("Email is already registered")

    user_count = db.scalar(select(func.count()).select_from(User)) or 0
    role = UserRole.ADMIN if user_count == 0 else UserRole.OPERATOR
    user = User(
        email=payload.email.lower(),
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, role.value)
    return AuthResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


def login_user(db: Session, payload: LoginRequest) -> AuthResponse:
    user = db.scalar(select(User).where(func.lower(User.email) == payload.email.lower()))
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise AuthenticationError("Invalid email or password")
    if not user.is_active:
        raise AuthenticationError("User account is inactive")

    token = create_access_token(user.id, user.role.value)
    return AuthResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )
