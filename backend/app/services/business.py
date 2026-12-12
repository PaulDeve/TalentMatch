from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Career, Competency
from app.models.enums import AcademicStatus, UserRole, VacancyStatus
from app.models.identity import User
from app.models.optimization import AuditLog, Notification
from app.models.participation import (
    Company,
    CompanyUser,
    Student,
    Vacancy,
    VacancyCompetency,
    VacancyRequirement,
    vacancy_careers,
)
from app.schemas.business import (
    CompanyCreate,
    CompanyUpdate,
    CompanyUserCreate,
    VacancyCompetencyInput,
    VacancyCreate,
    VacancyRequirementInput,
    VacancyUpdate,
)

STAFF_ROLES = {UserRole.ADMIN, UserRole.COORDINATOR}


def _not_found(entity: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} no encontrado.")


def _audit(
    db: Session,
    *,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: int,
    fields: list[str] | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details={"fields": sorted(fields)} if fields else None,
        )
    )


def _commit(db: Session, entity: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No se pudo guardar {entity}; revise identificadores únicos y relaciones.",
        ) from exc


def _require_company_access(db: Session, company_id: int, actor: User) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise _not_found("Empresa")
    role_names = {role.name for role in actor.roles}
    if role_names.intersection(STAFF_ROLES):
        return company
    if UserRole.COMPANY not in role_names:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tiene permisos para esta empresa.")
    membership_id = db.scalar(
        select(CompanyUser.id).where(
            CompanyUser.company_id == company_id,
            CompanyUser.user_id == actor.id,
        )
    )
    if membership_id is None:
        raise _not_found("Empresa")
    return company


def _company_query_for_actor(db: Session, actor: User):
    statement = select(Company)
    role_names = {role.name for role in actor.roles}
    if not role_names.intersection(STAFF_ROLES):
        if UserRole.COMPANY not in role_names:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tiene permisos para empresas.")
        statement = statement.join(CompanyUser, CompanyUser.company_id == Company.id).where(
            CompanyUser.user_id == actor.id
        )
    return statement


def list_companies(
    db: Session,
    actor: User,
    *,
    limit: int,
    offset: int,
    search: str | None,
    sector: str | None,
    active_only: bool,
) -> tuple[list[Company], int]:
    statement = _company_query_for_actor(db, actor)
    count_statement = select(func.count(func.distinct(Company.id)))
    role_names = {role.name for role in actor.roles}
    if not role_names.intersection(STAFF_ROLES):
        count_statement = count_statement.join(CompanyUser, CompanyUser.company_id == Company.id).where(
            CompanyUser.user_id == actor.id
        )
    if active_only:
        statement = statement.where(Company.is_active.is_(True))
        count_statement = count_statement.where(Company.is_active.is_(True))
    if search:
        term = f"%{search.strip()}%"
        criterion = or_(Company.commercial_name.ilike(term), Company.tax_id.ilike(term))
        statement = statement.where(criterion)
        count_statement = count_statement.where(criterion)
    if sector:
        statement = statement.where(Company.sector.ilike(f"%{sector.strip()}%"))
        count_statement = count_statement.where(Company.sector.ilike(f"%{sector.strip()}%"))
    total = db.scalar(count_statement) or 0
    items = list(
        db.scalars(
            statement.distinct().order_by(Company.commercial_name, Company.id).limit(limit).offset(offset)
        )
    )
    return items, total


def get_company(db: Session, company_id: int, actor: User) -> Company:
    _require_company_access(db, company_id, actor)
    return db.get(Company, company_id)


def create_company(db: Session, payload: CompanyCreate, *, actor: User) -> Company:
    company = Company(**payload.model_dump())
    if company.institutional_email is not None:
        company.institutional_email = str(company.institutional_email)
    db.add(company)
    db.flush()
    _audit(db, actor=actor, action="company.created", entity_type="company", entity_id=company.id)
    _commit(db, "la empresa")
    db.refresh(company)
    return company


def update_company(
    db: Session,
    company_id: int,
    payload: CompanyUpdate,
    *,
    actor: User,
) -> Company:
    company = _require_company_access(db, company_id, actor)
    changes = payload.model_dump(exclude_unset=True)
    if "commercial_name" in changes and changes["commercial_name"] is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El nombre comercial no puede ser nulo.",
        )
    if UserRole.COMPANY in {role.name for role in actor.roles}:
        if "is_active" in changes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo la universidad puede cambiar el estado de una empresa.",
            )
    if changes.get("institutional_email") is not None:
        changes["institutional_email"] = str(changes["institutional_email"])
    for field, value in changes.items():
        setattr(company, field, value)
    if changes:
        _audit(
            db,
            actor=actor,
            action="company.updated",
            entity_type="company",
            entity_id=company.id,
            fields=list(changes),
        )
    _commit(db, "la empresa")
    db.refresh(company)
    return company


def add_company_user(
    db: Session,
    company_id: int,
    payload: CompanyUserCreate,
    *,
    actor: User,
) -> CompanyUser:
    _require_company_access(db, company_id, actor)
    user = db.scalar(select(User).options(selectinload(User.roles)).where(User.id == payload.user_id))
    if user is None:
        raise _not_found("Usuario")
    if UserRole.COMPANY not in {role.name for role in user.roles}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Solo se pueden asociar usuarios que tengan el rol de empresa.",
        )
    membership = CompanyUser(
        company_id=company_id,
        user_id=user.id,
        is_company_admin=payload.is_company_admin,
    )
    db.add(membership)
    db.flush()
    _audit(
        db,
        actor=actor,
        action="company.user_added",
        entity_type="company_user",
        entity_id=membership.id,
    )
    _commit(db, "el usuario de empresa")
    return membership


def list_company_users(db: Session, company_id: int, *, actor: User) -> list[CompanyUser]:
    _require_company_access(db, company_id, actor)
    return list(
        db.scalars(
            select(CompanyUser)
            .options(selectinload(CompanyUser.user))
            .where(CompanyUser.company_id == company_id)
            .order_by(CompanyUser.id)
        )
    )


def remove_company_user(db: Session, company_id: int, user_id: int, *, actor: User) -> None:
    _require_company_access(db, company_id, actor)
    membership = db.scalar(
        select(CompanyUser).where(
            CompanyUser.company_id == company_id,
            CompanyUser.user_id == user_id,
        )
    )
    if membership is None:
        raise _not_found("Usuario de empresa")
    _audit(
        db,
        actor=actor,
        action="company.user_removed",
        entity_type="company_user",
        entity_id=membership.id,
    )
    db.delete(membership)
    _commit(db, "el usuario de empresa")


def _check_unique_ids(ids: list[int], label: str) -> None:
    if len(set(ids)) != len(ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"No se permiten {label} duplicadas.",
        )


def _validate_references(
    db: Session,
    *,
    career_ids: list[int],
    competency_requirements: list[VacancyCompetencyInput],
) -> tuple[list[Career], list[Competency]]:
    _check_unique_ids(career_ids, "carreras")
    _check_unique_ids(
        [requirement.competency_id for requirement in competency_requirements],
        "competencias",
    )
    careers = list(db.scalars(select(Career).where(Career.id.in_(career_ids))))
    if len(careers) != len(career_ids) or any(not career.is_active for career in careers):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Todas las carreras aceptadas deben existir y estar activas.",
        )
    competency_ids = [item.competency_id for item in competency_requirements]
    competencies = (
        list(db.scalars(select(Competency).where(Competency.id.in_(competency_ids))))
        if competency_ids
        else []
    )
    if len(competencies) != len(competency_ids) or any(not item.is_active for item in competencies):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Todas las competencias requeridas deben existir y estar activas.",
        )
    if competency_requirements:
        weight_total = sum(
            (item.weight_percent for item in competency_requirements), start=Decimal("0")
        )
        if weight_total != Decimal("100"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Los pesos de competencias deben sumar exactamente 100 % (actual: {weight_total} %).",
            )
    groups: dict[str, list[VacancyCompetencyInput]] = {}
    for requirement in competency_requirements:
        if requirement.alternative_group:
            if not requirement.is_mandatory:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Cada competencia de un grupo alternativo debe marcarse obligatoria; se aceptará cualquier una del grupo.",
                )
            groups.setdefault(requirement.alternative_group, []).append(requirement)
    if any(len(group) < 2 for group in groups.values()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cada grupo de competencias alternativas debe contener al menos dos opciones.",
        )
    return careers, competencies


def _validate_requirement_groups(requirements: list[VacancyRequirementInput]) -> None:
    groups: dict[str, list[VacancyRequirementInput]] = {}
    for requirement in requirements:
        if requirement.alternative_group:
            if not requirement.is_mandatory:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Cada requisito de un grupo alternativo debe marcarse obligatorio; se aceptará cualquier uno del grupo.",
                )
            groups.setdefault(requirement.alternative_group, []).append(requirement)
    if any(len(group) < 2 for group in groups.values()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cada grupo de requisitos alternativos debe contener al menos dos opciones.",
        )


def _validate_publication(
    *,
    status_value: VacancyStatus,
    career_ids: list[int],
    competency_requirements: list[VacancyCompetencyInput],
) -> None:
    if status_value != VacancyStatus.OPEN:
        return
    if not career_ids:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Una vacante publicada debe aceptar al menos una carrera.",
        )
    if not competency_requirements:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Una vacante publicada debe definir competencias y ponderaciones.",
        )
    if not any(item.is_mandatory or item.alternative_group for item in competency_requirements):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Defina al menos una competencia obligatoria o un grupo de competencias alternativas.",
        )


def _load_vacancy(db: Session, vacancy_id: int) -> Vacancy:
    vacancy = db.scalar(
        select(Vacancy)
        .options(
            selectinload(Vacancy.careers),
            selectinload(Vacancy.competency_requirements).selectinload(VacancyCompetency.competency),
            selectinload(Vacancy.requirements),
        )
        .where(Vacancy.id == vacancy_id)
    )
    if vacancy is None:
        raise _not_found("Vacante")
    return vacancy


def list_vacancies(
    db: Session,
    actor: User,
    *,
    limit: int,
    offset: int,
    company_id: int | None,
    career_id: int | None,
    status_filter: VacancyStatus | None,
    search: str | None,
) -> tuple[list[Vacancy], int]:
    role_names = {role.name for role in actor.roles}
    statement = select(Vacancy).options(
        selectinload(Vacancy.careers),
        selectinload(Vacancy.competency_requirements).selectinload(VacancyCompetency.competency),
        selectinload(Vacancy.requirements),
    )
    count_statement = select(func.count(func.distinct(Vacancy.id)))
    if not role_names.intersection(STAFF_ROLES):
        if UserRole.COMPANY not in role_names:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No tiene permisos para vacantes.")
        statement = statement.join(CompanyUser, CompanyUser.company_id == Vacancy.company_id).where(
            CompanyUser.user_id == actor.id
        )
        count_statement = count_statement.join(
            CompanyUser, CompanyUser.company_id == Vacancy.company_id
        ).where(CompanyUser.user_id == actor.id)
    if company_id is not None:
        _require_company_access(db, company_id, actor)
        statement = statement.where(Vacancy.company_id == company_id)
        count_statement = count_statement.where(Vacancy.company_id == company_id)
    if career_id is not None:
        statement = statement.join(vacancy_careers).where(vacancy_careers.c.career_id == career_id)
        count_statement = count_statement.join(vacancy_careers).where(
            vacancy_careers.c.career_id == career_id
        )
    if status_filter is not None:
        statement = statement.where(Vacancy.status == status_filter)
        count_statement = count_statement.where(Vacancy.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(Vacancy.title.ilike(term), Vacancy.professional_area.ilike(term))
        )
        count_statement = count_statement.where(
            or_(Vacancy.title.ilike(term), Vacancy.professional_area.ilike(term))
        )
    total = db.scalar(count_statement) or 0
    items = list(
        db.scalars(
            statement.distinct()
            .order_by(Vacancy.created_at.desc(), Vacancy.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total


def get_vacancy(db: Session, vacancy_id: int, actor: User) -> Vacancy:
    vacancy = _load_vacancy(db, vacancy_id)
    _require_company_access(db, vacancy.company_id, actor)
    return vacancy


def create_vacancy(
    db: Session,
    payload: VacancyCreate,
    *,
    actor: User,
) -> Vacancy:
    role_names = {role.name for role in actor.roles}
    if UserRole.COMPANY in role_names:
        memberships = list(
            db.scalars(
                select(CompanyUser.company_id).where(CompanyUser.user_id == actor.id)
            )
        )
        if payload.company_id is not None and payload.company_id not in memberships:
            raise _not_found("Empresa")
        if len(memberships) != 1 and payload.company_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Indique la empresa a la que pertenece esta vacante.",
            )
        company_id = payload.company_id or memberships[0]
    else:
        company_id = payload.company_id
        if company_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La empresa es obligatoria.",
            )
    company = _require_company_access(db, company_id, actor)
    if not company.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No se pueden registrar vacantes para una empresa inactiva.",
        )

    careers, _competencies = _validate_references(
        db,
        career_ids=payload.career_ids,
        competency_requirements=payload.competencies,
    )
    _validate_requirement_groups(payload.requirements)
    vacancy = Vacancy(
        company_id=company_id,
        title=payload.title,
        professional_area=payload.professional_area,
        description=payload.description,
        capacity=payload.capacity,
        minimum_semester=payload.minimum_semester,
        minimum_average=payload.minimum_average,
        experience_required=payload.experience_required,
        modality=payload.modality,
        schedule=payload.schedule,
        duration_weeks=payload.duration_weeks,
        available_from=payload.available_from,
        available_until=payload.available_until,
        status=VacancyStatus.DRAFT,
        careers=careers,
    )
    vacancy.competency_requirements = [
        VacancyCompetency(
            competency_id=item.competency_id,
            minimum_score=item.minimum_score,
            weight=item.weight_percent / Decimal("100"),
            is_mandatory=item.is_mandatory,
            alternative_group=item.alternative_group,
        )
        for item in payload.competencies
    ]
    vacancy.requirements = [VacancyRequirement(**item.model_dump()) for item in payload.requirements]
    db.add(vacancy)
    db.flush()
    _audit(db, actor=actor, action="vacancy.created", entity_type="vacancy", entity_id=vacancy.id)
    _commit(db, "la vacante")
    return _load_vacancy(db, vacancy.id)


def update_vacancy(
    db: Session,
    vacancy_id: int,
    payload: VacancyUpdate,
    *,
    actor: User,
) -> Vacancy:
    vacancy = _load_vacancy(db, vacancy_id)
    _require_company_access(db, vacancy.company_id, actor)
    explicitly_set = payload.model_fields_set
    collection_fields = {"career_ids", "competencies", "requirements"}
    if any(field in explicitly_set and getattr(payload, field) is None for field in collection_fields):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Las listas de carreras, competencias y requisitos no pueden ser nulas.",
        )
    career_ids = payload.career_ids if "career_ids" in explicitly_set else None
    competency_inputs = payload.competencies if "competencies" in explicitly_set else None
    requirement_inputs = payload.requirements if "requirements" in explicitly_set else None
    changes: dict[str, Any] = payload.model_dump(
        exclude_unset=True,
        exclude={"career_ids", "competencies", "requirements"},
    )

    effective_career_ids = (
        career_ids if career_ids is not None else [career.id for career in vacancy.careers]
    )
    effective_competencies = competency_inputs if competency_inputs is not None else [
        VacancyCompetencyInput(
            competency_id=item.competency_id,
            minimum_score=item.minimum_score,
            weight_percent=item.weight * Decimal("100"),
            is_mandatory=item.is_mandatory,
            alternative_group=item.alternative_group,
        )
        for item in vacancy.competency_requirements
    ]
    required_fields = {"title", "professional_area", "description", "capacity", "status"}
    if any(field in changes and changes[field] is None for field in required_fields):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Los campos obligatorios de una vacante no pueden ser nulos.",
        )
    effective_start = changes.get("available_from", vacancy.available_from)
    effective_end = changes.get("available_until", vacancy.available_until)
    if effective_start is not None and effective_end is not None and effective_end < effective_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La fecha de cierre debe ser posterior o igual a la fecha de inicio.",
        )
    effective_status = changes.get("status", vacancy.status)
    careers, _competencies = _validate_references(
        db,
        career_ids=effective_career_ids,
        competency_requirements=effective_competencies,
    )
    effective_requirements = requirement_inputs if requirement_inputs is not None else [
        VacancyRequirementInput(
            requirement_type=item.requirement_type,
            description=item.description,
            is_mandatory=item.is_mandatory,
            alternative_group=item.alternative_group,
        )
        for item in vacancy.requirements
    ]
    _validate_requirement_groups(effective_requirements)
    _validate_publication(
        status_value=effective_status,
        career_ids=effective_career_ids,
        competency_requirements=effective_competencies,
    )

    was_open = vacancy.status == VacancyStatus.OPEN
    for field, value in changes.items():
        setattr(vacancy, field, value)
    if not was_open and effective_status == VacancyStatus.OPEN:
        vacancy.published_at = datetime.now(timezone.utc)
    if career_ids is not None:
        vacancy.careers = careers
    if competency_inputs is not None:
        vacancy.competency_requirements = []
        db.flush()
        vacancy.competency_requirements = [
            VacancyCompetency(
                competency_id=item.competency_id,
                minimum_score=item.minimum_score,
                weight=item.weight_percent / Decimal("100"),
                is_mandatory=item.is_mandatory,
                alternative_group=item.alternative_group,
            )
            for item in competency_inputs
        ]
    if requirement_inputs is not None:
        vacancy.requirements = [
            VacancyRequirement(**item.model_dump()) for item in requirement_inputs
        ]
    changed_fields = list(changes)
    if career_ids is not None:
        changed_fields.append("career_ids")
    if competency_inputs is not None:
        changed_fields.append("competencies")
    if requirement_inputs is not None:
        changed_fields.append("requirements")
    if changed_fields:
        _audit(
            db,
            actor=actor,
            action="vacancy.updated",
            entity_type="vacancy",
            entity_id=vacancy.id,
            fields=changed_fields,
        )
    if not was_open and effective_status == VacancyStatus.OPEN:
        for student_user_id in db.scalars(
            select(Student.user_id).where(
                Student.academic_status == AcademicStatus.ACTIVE,
                Student.user_id.is_not(None),
            )
        ):
            db.add(
                Notification(
                    user_id=student_user_id,
                    title="Nueva oportunidad publicada",
                    message=f"{vacancy.company.commercial_name} publicó {vacancy.title}.",
                )
            )
    _commit(db, "la vacante")
    return _load_vacancy(db, vacancy.id)
