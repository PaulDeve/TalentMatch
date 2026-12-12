from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database.session import get_db
from app.models.enums import UserRole
from app.models.identity import User
from app.models.optimization import Notification
from app.schemas.auth import (
    ChangePasswordRequest,
    CompanyRegistrationRequest,
    LoginRequest,
    StudentRegistrationRequest,
    TokenResponse,
    UserCreateRequest,
    UserListResponse,
    UserResponse,
    UserStatusRequest,
)
from app.security.dependencies import get_current_user, require_roles
from app.security.passwords import hash_password, verify_password
from app.security.tokens import create_access_token, get_jwt_secret
from app.services.users import (
    change_password,
    create_user,
    list_users,
    register_company,
    register_student,
    set_user_active,
)

router = APIRouter()
DUMMY_PASSWORD_HASH = hash_password("invalid-account-placeholder")


def _user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        roles=sorted((role.name for role in user.roles), key=lambda role: role.value),
    )


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    get_jwt_secret()
    identifier = payload.identifier or payload.email or payload.username
    user = db.scalar(
        select(User)
        .options(selectinload(User.roles))
        .where(
            (User.email == identifier.lower())
            | (User.username == identifier.lower())
        )
    )
    password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    valid_password = verify_password(payload.password, password_hash)
    if user is None or not valid_password or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(str(user.id), user.auth_version)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=_user_response(user),
    )


@router.post(
    "/auth/register/student",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_student_account(
    payload: StudentRegistrationRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    get_jwt_secret()
    user = register_student(db, payload)
    token, expires_in = create_access_token(str(user.id), user.auth_version)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=_user_response(user),
    )


@router.post(
    "/auth/register/company",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_company_account(
    payload: CompanyRegistrationRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    get_jwt_secret()
    user = register_company(db, payload)
    token, expires_in = create_access_token(str(user.id), user.auth_version)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=_user_response(user),
    )


@router.get("/auth/me", response_model=UserResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserResponse:
    return _user_response(current_user)


@router.get("/notifications")
def read_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    notifications = list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == current_user.id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(100)
        )
    )
    return [
        {
            "id": notification.id,
            "title": notification.title,
            "message": notification.message,
            "is_read": notification.is_read,
            "created_at": notification.created_at,
        }
        for notification in notifications
    ]


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == current_user.id,
        )
    )
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notificación no encontrada.")
    notification.is_read = True
    db.commit()
    return {"id": notification.id, "is_read": True}


@router.post("/auth/change-password", response_model=TokenResponse)
def update_own_password(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TokenResponse:
    user = change_password(db, target=current_user, payload=payload)
    token, expires_in = create_access_token(str(user.id), user.auth_version)
    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=_user_response(user),
    )


@router.get("/admin/users", response_model=UserListResponse)
def read_users(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_roles(UserRole.ADMIN)),
) -> UserListResponse:
    users, total = list_users(db, limit=limit, offset=offset)
    return UserListResponse(
        items=[_user_response(user) for user in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/admin/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_managed_user(
    payload: UserCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles(UserRole.ADMIN)),
) -> UserResponse:
    return _user_response(create_user(db, payload, actor=admin))


@router.patch("/admin/users/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: int,
    payload: UserStatusRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles(UserRole.ADMIN)),
) -> UserResponse:
    target = db.scalar(select(User).options(selectinload(User.roles)).where(User.id == user_id))
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")
    return _user_response(set_user_active(db, target=target, is_active=payload.is_active, actor=admin))
