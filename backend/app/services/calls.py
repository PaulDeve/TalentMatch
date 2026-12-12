from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.calls import Call
from app.models.catalog import Career
from app.models.enums import AcademicStatus, CallStatus, VacancyStatus
from app.models.identity import User
from app.models.optimization import AuditLog
from app.models.participation import Company, Student, Vacancy
from app.schemas.calls import CallCreate, CallUpdate


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Convocatoria no encontrada.")


def _load_call(db: Session, call_id: int) -> Call:
    call = db.scalar(
        select(Call)
        .options(selectinload(Call.students), selectinload(Call.vacancies))
        .where(Call.id == call_id)
    )
    if call is None:
        raise _not_found()
    return call


def _audit(db: Session, *, actor: User, action: str, call: Call, fields: list[str] | None = None) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor.id,
            action=action,
            entity_type="call",
            entity_id=str(call.id),
            details={"fields": sorted(fields)} if fields else None,
        )
    )


def _save(db: Session, call: Call) -> Call:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar la convocatoria; verifique que el nombre y período no estén duplicados.",
        ) from exc
    return _load_call(db, call.id)


def _validate_participants(
    db: Session,
    *,
    student_ids: list[int],
    vacancy_ids: list[int],
) -> tuple[list[Student], list[Vacancy]]:
    students = (
        list(
            db.scalars(
                select(Student)
                .join(Career, Career.id == Student.career_id)
                .where(
                    Student.id.in_(student_ids),
                    Student.academic_status == AcademicStatus.ACTIVE,
                    Career.is_active.is_(True),
                )
                .order_by(Student.code, Student.id)
            )
        )
        if student_ids
        else []
    )
    if len(students) != len(student_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Todos los estudiantes deben existir, estar activos y pertenecer a carreras activas.",
        )

    vacancies = (
        list(
            db.scalars(
                select(Vacancy)
                .join(Company, Company.id == Vacancy.company_id)
                .where(
                    Vacancy.id.in_(vacancy_ids),
                    Vacancy.status == VacancyStatus.OPEN,
                    Company.is_active.is_(True),
                )
                .order_by(Vacancy.title, Vacancy.id)
            )
        )
        if vacancy_ids
        else []
    )
    if len(vacancies) != len(vacancy_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Todas las vacantes deben estar publicadas y pertenecer a empresas activas.",
        )
    return students, vacancies


def list_calls(
    db: Session,
    *,
    limit: int,
    offset: int,
    status_filter: CallStatus | None,
    search: str | None,
) -> tuple[list[Call], int]:
    statement = select(Call).options(selectinload(Call.students), selectinload(Call.vacancies))
    count_statement = select(func.count(Call.id))
    if status_filter is not None:
        statement = statement.where(Call.status == status_filter)
        count_statement = count_statement.where(Call.status == status_filter)
    if search:
        term = f"%{search.strip()}%"
        criterion = or_(Call.name.ilike(term), Call.academic_period.ilike(term))
        statement = statement.where(criterion)
        count_statement = count_statement.where(criterion)
    total = db.scalar(count_statement) or 0
    calls = list(
        db.scalars(
            statement.order_by(Call.created_at.desc(), Call.id.desc()).limit(limit).offset(offset)
        )
    )
    return calls, total


def get_call(db: Session, call_id: int) -> Call:
    return _load_call(db, call_id)


def create_call(db: Session, payload: CallCreate, *, actor: User) -> Call:
    students, vacancies = _validate_participants(
        db,
        student_ids=payload.student_ids,
        vacancy_ids=payload.vacancy_ids,
    )
    call = Call(
        name=payload.name,
        academic_period=payload.academic_period,
        opens_on=payload.opens_on,
        closes_on=payload.closes_on,
        description=payload.description,
        status=CallStatus.DRAFT,
        students=students,
        vacancies=vacancies,
    )
    db.add(call)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar la convocatoria; verifique que el nombre y período no estén duplicados.",
        ) from exc
    _audit(db, actor=actor, action="call.created", call=call)
    return _save(db, call)


def update_call(db: Session, call_id: int, payload: CallUpdate, *, actor: User) -> Call:
    call = _load_call(db, call_id)
    fields_set = payload.model_fields_set
    values = payload.model_dump(exclude_unset=True, exclude={"student_ids", "vacancy_ids", "status"})
    student_ids = payload.student_ids if "student_ids" in fields_set else None
    vacancy_ids = payload.vacancy_ids if "vacancy_ids" in fields_set else None

    required_fields = {"name", "academic_period", "opens_on", "closes_on"}
    if any(field in values and values[field] is None for field in required_fields):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El nombre, período y fechas de la convocatoria no pueden ser nulos.",
        )
    if any(field in fields_set and getattr(payload, field) is None for field in {"student_ids", "vacancy_ids"}):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Las listas de estudiantes y vacantes no pueden ser nulas.",
        )

    effective_students = student_ids if student_ids is not None else [student.id for student in call.students]
    effective_vacancies = vacancy_ids if vacancy_ids is not None else [vacancy.id for vacancy in call.vacancies]
    effective_opens_on = values.get("opens_on", call.opens_on)
    effective_closes_on = values.get("closes_on", call.closes_on)
    if effective_closes_on < effective_opens_on:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La fecha de cierre debe ser igual o posterior a la fecha de inicio.",
        )

    target_status = payload.status if "status" in fields_set else call.status
    if target_status is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El estado de la convocatoria no puede ser nulo.",
        )
    validated_students: list[Student] | None = None
    validated_vacancies: list[Vacancy] | None = None
    if call.status == CallStatus.DRAFT:
        if target_status not in {CallStatus.DRAFT, CallStatus.OPEN, CallStatus.CANCELLED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La convocatoria debe publicarse antes de pasar a otra etapa.",
            )
        if target_status == CallStatus.OPEN:
            validated_students, validated_vacancies = _validate_participants(
                db,
                student_ids=effective_students,
                vacancy_ids=effective_vacancies,
            )
            if not validated_students or not validated_vacancies:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Para publicar una convocatoria debe incluir al menos un estudiante activo y una vacante publicada.",
                )
    elif call.status == CallStatus.OPEN:
        if values or student_ids is not None or vacancy_ids is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Una convocatoria publicada no puede editarse; cancélela para detener su proceso.",
            )
        if target_status not in {CallStatus.OPEN, CallStatus.CANCELLED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Las siguientes etapas se habilitan cuando exista el proceso de evaluación correspondiente.",
            )
    elif call.status == CallStatus.CANCELLED:
        if target_status != CallStatus.CANCELLED or values or student_ids is not None or vacancy_ids is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Una convocatoria cancelada no se puede reactivar ni editar.",
            )
        return call
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El estado de esta convocatoria es administrado por el proceso de evaluación.",
        )

    if (student_ids is not None or vacancy_ids is not None) and validated_students is None:
        validated_students, validated_vacancies = _validate_participants(
            db,
            student_ids=effective_students,
            vacancy_ids=effective_vacancies,
        )
    changed_fields = list(values)
    for field, value in values.items():
        setattr(call, field, value)
    if student_ids is not None:
        call.students = validated_students or []
        changed_fields.append("student_ids")
    if vacancy_ids is not None:
        call.vacancies = validated_vacancies or []
        changed_fields.append("vacancy_ids")
    if target_status == CallStatus.OPEN and call.status == CallStatus.DRAFT:
        call.students = validated_students or []
        call.vacancies = validated_vacancies or []
    if target_status != call.status:
        call.status = target_status
        changed_fields.append("status")

    if changed_fields:
        _audit(
            db,
            actor=actor,
            action="call.updated",
            call=call,
            fields=changed_fields,
        )
    return _save(db, call) if changed_fields else call
