from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from uuid import uuid4

from app.models.catalog import Career
from app.models.enums import AcademicStatus, UserRole
from app.models.identity import Role, User, user_roles
from app.models.optimization import AuditLog
from app.models.participation import Company, CompanyUser, Student
from app.schemas.auth import (
    ChangePasswordRequest,
    CompanyRegistrationRequest,
    StudentRegistrationRequest,
    UserCreateRequest,
)
from app.security.passwords import hash_password, verify_password


def create_user(
    db: Session,
    payload: UserCreateRequest,
    *,
    actor: User | None,
) -> User:
    if db.scalar(select(User.id).where(User.email == payload.email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El correo ya está registrado.")
    username = payload.username or payload.email.split("@", 1)[0].lower()
    if db.scalar(select(User.id).where(User.username == username)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El nombre de usuario ya está registrado.")

    roles = list(db.scalars(select(Role).where(Role.name.in_(payload.roles))))
    if len(roles) != len(payload.roles):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="El catálogo de roles no está inicializado. Aplique las migraciones.",
        )

    user = User(
        username=username,
        email=payload.email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        roles=roles,
    )
    db.add(user)
    try:
        db.flush()
        db.add(
            AuditLog(
                actor_user_id=actor.id if actor else None,
                action="user.created",
                entity_type="user",
                entity_id=str(user.id),
                details={"roles": sorted(role.name.value for role in roles)},
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo crear el usuario; revise si el correo ya existe.",
        ) from exc
    db.refresh(user)
    return user


def _create_public_user(
    db: Session,
    *,
    email: str,
    password: str,
    display_name: str,
    role_name: UserRole,
) -> User:
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El correo ya está registrado.")

    role = db.scalar(select(Role).where(Role.name == role_name))
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="El catálogo de roles no está inicializado. Aplique las migraciones.",
        )

    user = User(
        username=f"self-{uuid4().hex}",
        email=email,
        password_hash=hash_password(password),
        display_name=display_name,
        roles=[role],
    )
    db.add(user)
    db.flush()
    return user


def register_student(db: Session, payload: StudentRegistrationRequest) -> User:
    career = db.scalar(
        select(Career).where(
            Career.id == payload.career_id,
            Career.is_active.is_(True),
        )
    )
    if career is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Seleccione una carrera activa.",
        )

    try:
        user = _create_public_user(
            db,
            email=str(payload.email),
            password=payload.password,
            display_name=f"{payload.first_name} {payload.last_name}",
            role_name=UserRole.STUDENT,
        )
        db.add(
            Student(
                user_id=user.id,
                career_id=career.id,
                code=f"REG-{uuid4().hex.upper()}",
                first_name=payload.first_name,
                last_name=payload.last_name,
                email=str(payload.email),
                professional_summary=payload.professional_summary,
                semester=payload.semester,
                academic_status=AcademicStatus.ACTIVE,
                availability_hours_per_week=payload.availability_hours_per_week,
                preferred_modality=payload.preferred_modality,
            )
        )
        db.add(
            AuditLog(
                actor_user_id=None,
                action="user.self_registered",
                entity_type="user",
                entity_id=str(user.id),
                details={"role": UserRole.STUDENT.value},
            )
        )
        db.flush()
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El correo o perfil ya está registrado.",
        ) from exc

    db.refresh(user)
    return user


def register_company(db: Session, payload: CompanyRegistrationRequest) -> User:
    company_values = payload.company.model_dump()
    company_values["institutional_email"] = (
        str(payload.company.institutional_email)
        if payload.company.institutional_email is not None
        else str(payload.email)
    )
    if company_values["contact_name"] is None:
        company_values["contact_name"] = payload.display_name

    try:
        user = _create_public_user(
            db,
            email=str(payload.email),
            password=payload.password,
            display_name=payload.display_name,
            role_name=UserRole.COMPANY,
        )
        company = Company(**company_values)
        db.add(company)
        db.flush()
        db.add(
            CompanyUser(
                company_id=company.id,
                user_id=user.id,
                is_company_admin=True,
            )
        )
        db.add(
            AuditLog(
                actor_user_id=None,
                action="user.self_registered",
                entity_type="user",
                entity_id=str(user.id),
                details={"role": UserRole.COMPANY.value},
            )
        )
        db.flush()
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El correo o la identificación tributaria ya está registrada.",
        ) from exc

    db.refresh(user)
    return user


def list_users(db: Session, *, limit: int, offset: int) -> tuple[list[User], int]:
    users = list(
        db.scalars(
            select(User)
            .options(selectinload(User.roles))
            .order_by(User.id)
            .limit(limit)
            .offset(offset)
        )
    )
    total = db.scalar(select(func.count(User.id))) or 0
    return users, total


def set_user_active(
    db: Session,
    *,
    target: User,
    is_active: bool,
    actor: User,
) -> User:
    if target.is_active == is_active:
        return target

    if target.id == actor.id and not is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No puede desactivar su propia cuenta.",
        )

    target_is_admin = any(role.name == UserRole.ADMIN for role in target.roles)
    if target.is_active and target_is_admin and not is_active:
        active_admin_ids = list(
            db.scalars(
                select(User.id)
                .join(user_roles, user_roles.c.user_id == User.id)
                .join(Role, Role.id == user_roles.c.role_id)
                .where(User.is_active.is_(True), Role.name == UserRole.ADMIN)
                .with_for_update()
            )
        )
        if len(active_admin_ids) <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No se puede desactivar al último administrador activo.",
            )

    target.is_active = is_active
    db.add(
        AuditLog(
            actor_user_id=actor.id,
            action="user.activated" if is_active else "user.deactivated",
            entity_type="user",
            entity_id=str(target.id),
        )
    )
    db.commit()
    db.refresh(target)
    return target


def change_password(
    db: Session,
    *,
    target: User,
    payload: ChangePasswordRequest,
) -> User:
    user = db.scalar(
        select(User)
        .options(selectinload(User.roles))
        .where(User.id == target.id)
        .with_for_update()
    )
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La cuenta ya no está disponible.",
        )
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contraseña actual no es correcta.",
        )
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La nueva contraseña debe ser diferente de la actual.",
        )

    user.password_hash = hash_password(payload.new_password)
    user.auth_version += 1
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user.password_changed",
            entity_type="user",
            entity_id=str(user.id),
        )
    )
    db.commit()
    db.refresh(user)
    return user
