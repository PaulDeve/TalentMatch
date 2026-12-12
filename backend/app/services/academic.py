from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Career, Competency
from app.models.enums import CompetencyCategory, UserRole, ValidationStatus
from app.models.identity import User
from app.models.optimization import AuditLog
from app.models.participation import Student, StudentCompetency, StudentEvidence
from app.schemas.academic import (
    CareerCreate,
    CareerUpdate,
    CompetencyCreate,
    CompetencyUpdate,
    StudentCompetencyCreate,
    StudentCreate,
    StudentUpdate,
)


def _not_found(entity: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} no encontrado.")


def _audit(
    db: Session,
    *,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: int,
    changed_fields: list[str] | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details={"fields": sorted(changed_fields)} if changed_fields else None,
        )
    )


def _commit(db: Session, entity_name: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"No se pudo guardar {entity_name}; verifique códigos, correos y relaciones duplicadas.",
        ) from exc


def list_careers(
    db: Session,
    *,
    limit: int,
    offset: int,
    search: str | None,
    active_only: bool,
) -> tuple[list[Career], int]:
    statement = select(Career)
    count_statement = select(func.count(Career.id))
    if active_only:
        statement = statement.where(Career.is_active.is_(True))
        count_statement = count_statement.where(Career.is_active.is_(True))
    if search:
        term = f"%{search.strip()}%"
        criterion = or_(Career.name.ilike(term), Career.code.ilike(term))
        statement = statement.where(criterion)
        count_statement = count_statement.where(criterion)
    total = db.scalar(count_statement) or 0
    items = list(db.scalars(statement.order_by(Career.name, Career.id).limit(limit).offset(offset)))
    return items, total


def create_career(db: Session, payload: CareerCreate, *, actor: User) -> Career:
    career = Career(**payload.model_dump())
    db.add(career)
    db.flush()
    _audit(db, actor=actor, action="career.created", entity_type="career", entity_id=career.id)
    _commit(db, "la carrera")
    db.refresh(career)
    return career


def update_career(
    db: Session, career_id: int, payload: CareerUpdate, *, actor: User
) -> Career:
    career = db.get(Career, career_id)
    if career is None:
        raise _not_found("Carrera")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(career, field, value)
    if changes:
        _audit(
            db,
            actor=actor,
            action="career.updated",
            entity_type="career",
            entity_id=career.id,
            changed_fields=list(changes),
        )
    _commit(db, "la carrera")
    db.refresh(career)
    return career


def list_competencies(
    db: Session,
    *,
    limit: int,
    offset: int,
    search: str | None,
    category: CompetencyCategory | None,
    active_only: bool,
) -> tuple[list[Competency], int]:
    statement = select(Competency)
    count_statement = select(func.count(Competency.id))
    criteria = []
    if active_only:
        criteria.append(Competency.is_active.is_(True))
    if search:
        term = f"%{search.strip()}%"
        criteria.append(or_(Competency.name.ilike(term), Competency.code.ilike(term)))
    if category is not None:
        criteria.append(Competency.category == category)
    if criteria:
        statement = statement.where(*criteria)
        count_statement = count_statement.where(*criteria)
    total = db.scalar(count_statement) or 0
    items = list(db.scalars(statement.order_by(Competency.name, Competency.id).limit(limit).offset(offset)))
    return items, total


def create_competency(db: Session, payload: CompetencyCreate, *, actor: User) -> Competency:
    competency = Competency(**payload.model_dump())
    db.add(competency)
    db.flush()
    _audit(
        db, actor=actor, action="competency.created", entity_type="competency", entity_id=competency.id
    )
    _commit(db, "la competencia")
    db.refresh(competency)
    return competency


def update_competency(
    db: Session, competency_id: int, payload: CompetencyUpdate, *, actor: User
) -> Competency:
    competency = db.get(Competency, competency_id)
    if competency is None:
        raise _not_found("Competencia")
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(competency, field, value)
    if changes:
        _audit(
            db,
            actor=actor,
            action="competency.updated",
            entity_type="competency",
            entity_id=competency.id,
            changed_fields=list(changes),
        )
    _commit(db, "la competencia")
    db.refresh(competency)
    return competency


def _ensure_active_career(db: Session, career_id: int) -> Career:
    career = db.get(Career, career_id)
    if career is None or not career.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La carrera indicada no existe o está inactiva.",
        )
    return career


def list_students(
    db: Session,
    *,
    limit: int,
    offset: int,
    search: str | None,
    career_id: int | None,
    academic_status: str | None,
) -> tuple[list[tuple[Student, str]], int]:
    statement = select(Student, Career.name).join(Career, Career.id == Student.career_id)
    count_statement = select(func.count(Student.id)).join(Career, Career.id == Student.career_id)
    if search:
        term = f"%{search.strip()}%"
        criterion = or_(
            Student.code.ilike(term),
            Student.first_name.ilike(term),
            Student.last_name.ilike(term),
            Student.email.ilike(term),
        )
        statement = statement.where(criterion)
        count_statement = count_statement.where(criterion)
    if career_id is not None:
        statement = statement.where(Student.career_id == career_id)
        count_statement = count_statement.where(Student.career_id == career_id)
    if academic_status is not None:
        statement = statement.where(Student.academic_status == academic_status)
        count_statement = count_statement.where(Student.academic_status == academic_status)
    total = db.scalar(count_statement) or 0
    result = db.execute(
        statement.order_by(Student.code, Student.id).limit(limit).offset(offset)
    ).all()
    return [(row[0], row[1]) for row in result], total


def get_student(db: Session, student_id: int) -> tuple[Student, str]:
    result = db.execute(
        select(Student, Career.name)
        .join(Career, Career.id == Student.career_id)
        .where(Student.id == student_id)
    ).first()
    if result is None:
        raise _not_found("Estudiante")
    return result[0], result[1]


def create_student(db: Session, payload: StudentCreate, *, actor: User) -> Student:
    _ensure_active_career(db, payload.career_id)
    values = payload.model_dump()
    if values["email"] is not None:
        values["email"] = str(values["email"])
    student = Student(**values, is_eligible=False)
    db.add(student)
    db.flush()
    _audit(db, actor=actor, action="student.created", entity_type="student", entity_id=student.id)
    _commit(db, "el estudiante")
    db.refresh(student)
    return student


def update_student(
    db: Session, student_id: int, payload: StudentUpdate, *, actor: User
) -> Student:
    student = db.get(Student, student_id)
    if student is None:
        raise _not_found("Estudiante")
    changes: dict[str, Any] = payload.model_dump(exclude_unset=True)
    if "career_id" in changes and changes["career_id"] is not None:
        _ensure_active_career(db, changes["career_id"])
    if changes.get("email") is not None:
        changes["email"] = str(changes["email"])
    for field, value in changes.items():
        setattr(student, field, value)
    if changes:
        _audit(
            db,
            actor=actor,
            action="student.updated",
            entity_type="student",
            entity_id=student.id,
            changed_fields=list(changes),
        )
    _commit(db, "el estudiante")
    db.refresh(student)
    return student


def link_student_portal_account(
    db: Session,
    student_id: int,
    *,
    user_email: str | None,
    actor: User,
) -> Student:
    student = db.scalar(
        select(Student).where(Student.id == student_id).with_for_update()
    )
    if student is None:
        raise _not_found("Estudiante")
    if user_email is None:
        if student.user_id is None:
            return student
        student.user_id = None
        action = "student.portal_account_unlinked"
    else:
        user = db.scalar(
            select(User)
            .options(selectinload(User.roles))
            .where(User.email == user_email)
        )
        if user is None:
            raise _not_found("Cuenta estudiantil")
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No se puede vincular una cuenta desactivada.",
            )
        if UserRole.STUDENT not in {role.name for role in user.roles}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La cuenta debe tener el rol estudiante.",
            )
        linked_student_id = db.scalar(
            select(Student.id).where(
                Student.user_id == user.id,
                Student.id != student.id,
            )
        )
        if linked_student_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La cuenta ya está vinculada a otro perfil estudiantil.",
            )
        if student.user_id == user.id:
            return student
        if student.user_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Desvincule la cuenta actual antes de asignar otra.",
            )
        student.user_id = user.id
        action = "student.portal_account_linked"

    _audit(
        db,
        actor=actor,
        action=action,
        entity_type="student",
        entity_id=student.id,
        changed_fields=["portal_account"],
    )
    _commit(db, "la cuenta del estudiante")
    db.refresh(student)
    return student


def list_student_competencies(
    db: Session, student_id: int
) -> list[tuple[StudentCompetency, Competency, list[StudentEvidence]]]:
    if db.get(Student, student_id) is None:
        raise _not_found("Estudiante")
    result = db.execute(
        select(StudentCompetency, Competency)
        .join(Competency, Competency.id == StudentCompetency.competency_id)
        .where(StudentCompetency.student_id == student_id)
        .order_by(Competency.name)
    ).all()
    items = []
    for student_competency, competency in result:
        evidence = list(
            db.scalars(
                select(StudentEvidence)
                .where(StudentEvidence.student_competency_id == student_competency.id)
                .order_by(StudentEvidence.id)
            )
        )
        items.append((student_competency, competency, evidence))
    return items


def add_student_competency(
    db: Session,
    student_id: int,
    payload: StudentCompetencyCreate,
    *,
    actor: User,
) -> StudentCompetency:
    student = db.get(Student, student_id)
    if student is None:
        raise _not_found("Estudiante")
    competency = db.get(Competency, payload.competency_id)
    if competency is None or not competency.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La competencia indicada no existe o está inactiva.",
        )

    assessment = StudentCompetency(
        student_id=student.id,
        competency_id=competency.id,
        score=payload.score,
        source=payload.source,
        validation_status=ValidationStatus.PENDING,
        assessed_at=payload.assessed_at,
    )
    db.add(assessment)
    try:
        db.flush()
        db.add(
            StudentEvidence(
                student_competency_id=assessment.id,
                evidence_type=payload.evidence_type,
                description=payload.evidence_description,
                uri=payload.evidence_uri,
                validation_status=ValidationStatus.PENDING,
            )
        )
        _audit(
            db,
            actor=actor,
            action="student_competency.submitted",
            entity_type="student_competency",
            entity_id=assessment.id,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El estudiante ya tiene un registro para esta competencia.",
        ) from exc
    db.refresh(assessment)
    return assessment


def review_student_competency(
    db: Session,
    student_id: int,
    assessment_id: int,
    *,
    score: Decimal,
    validation_status: ValidationStatus,
    actor: User,
) -> StudentCompetency:
    assessment = db.scalar(
        select(StudentCompetency)
        .where(
            StudentCompetency.id == assessment_id,
            StudentCompetency.student_id == student_id,
        )
        .with_for_update()
    )
    if assessment is None:
        raise _not_found("Evaluación de competencia")
    if assessment.validation_status != ValidationStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se pueden revisar evaluaciones pendientes; las ya resueltas requieren un nuevo procedimiento de validación.",
        )
    evidence_exists = db.scalar(
        select(StudentEvidence.id)
        .where(StudentEvidence.student_competency_id == assessment.id)
        .limit(1)
    )
    if evidence_exists is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede validar una competencia sin evidencia documentada.",
        )

    assessment.score = score
    assessment.validation_status = validation_status
    assessment.evaluator_user_id = actor.id
    assessment.assessed_at = date.today()
    for evidence in db.scalars(
        select(StudentEvidence).where(StudentEvidence.student_competency_id == assessment.id)
    ):
        evidence.validation_status = validation_status
        evidence.verified_by_user_id = actor.id
        evidence.verified_at = date.today()
    _audit(
        db,
        actor=actor,
        action=f"student_competency.{validation_status.value}",
        entity_type="student_competency",
        entity_id=assessment.id,
        changed_fields=["score", "validation_status", "evaluator_user_id"],
    )
    db.commit()
    db.refresh(assessment)
    return assessment


def get_career_by_id(db: Session, career_id: int) -> Career:
    career = db.get(Career, career_id)
    if career is None:
        raise _not_found("Carrera")
    return career


def get_competency_by_id(db: Session, competency_id: int) -> Competency:
    competency = db.get(Competency, competency_id)
    if competency is None:
        raise _not_found("Competencia")
    return competency
