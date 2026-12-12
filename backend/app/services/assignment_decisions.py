from collections import defaultdict
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.models.calls import Call
from app.models.catalog import Career
from app.models.enums import AssignmentDecisionStatus, UserRole
from app.models.identity import Role, User, user_roles
from app.models.optimization import (
    AssignmentDecision,
    AuditLog,
    Notification,
    OptimizationAssignment,
    OptimizationRun,
    ProposalTransition,
    RejectionIncident,
)
from app.models.participation import Company, CompanyUser, Student, Vacancy
from app.schemas.assignment_decisions import (
    AssignmentDecisionCreate,
    AssignmentDecisionEventResponse,
    AssignmentDecisionResponse,
    CompanyAssignmentResponse,
    CompanyAssignmentsPage,
    DecisionStage,
)

STAFF_ROLES = {UserRole.ADMIN, UserRole.COORDINATOR}


def _decision_stage(
    decisions: list[AssignmentDecisionEventResponse],
) -> DecisionStage:
    stage: DecisionStage = "awaiting_student"
    for decision in decisions:
        if decision.status == AssignmentDecisionStatus.REJECTED:
            rejection_role = (
                UserRole.STUDENT.value
                if stage == "awaiting_student"
                else UserRole.COMPANY.value
                if stage == "awaiting_company"
                else None
            )
            if decision.decision_role != rejection_role:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="El historial de decisiones de esta asignación es inconsistente.",
                )
            stage = "rejected"
        elif (
            decision.status == AssignmentDecisionStatus.ACCEPTED
            and decision.decision_role == UserRole.STUDENT.value
            and stage == "awaiting_student"
        ):
            stage = "awaiting_company"
        elif (
            decision.status == AssignmentDecisionStatus.ACCEPTED
            and decision.decision_role == UserRole.COMPANY.value
            and stage == "awaiting_company"
        ):
            stage = "awaiting_university"
        elif (
            decision.status == AssignmentDecisionStatus.INSTITUTIONALLY_CONFIRMED
            and decision.decision_role == "university"
            and stage == "awaiting_university"
        ):
            stage = "confirmed"
        elif (
            decision.status == AssignmentDecisionStatus.OBSERVED
            and decision.decision_role == "university"
            and stage == "awaiting_university"
        ):
            stage = "observed"
        elif (
            decision.status == AssignmentDecisionStatus.DENIED
            and decision.decision_role == "university"
            and stage == "awaiting_university"
        ):
            stage = "denied"
        elif (
            decision.status == AssignmentDecisionStatus.EXPIRED
            and stage in {"awaiting_student", "awaiting_company"}
        ):
            stage = "expired"
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="El historial de decisiones de esta asignación es inconsistente.",
            )
    return stage


def load_decisions(
    db: Session,
    assignment_ids: list[int],
) -> tuple[
    dict[int, list[AssignmentDecisionEventResponse]],
    dict[int, DecisionStage],
]:
    if not assignment_ids:
        return {}, {}
    rows = db.execute(
        select(AssignmentDecision, User.display_name)
        .outerjoin(User, User.id == AssignmentDecision.decided_by_user_id)
        .where(AssignmentDecision.assignment_id.in_(assignment_ids))
        .order_by(AssignmentDecision.created_at, AssignmentDecision.id)
    ).all()
    events: dict[int, list[AssignmentDecisionEventResponse]] = defaultdict(list)
    for decision, actor_name in rows:
        events[decision.assignment_id].append(
            AssignmentDecisionEventResponse(
                id=decision.id,
                status=decision.status,
                decision_role=decision.decision_role,
                actor_name=actor_name,
                notes=decision.notes,
                created_at=decision.created_at,
            )
        )
    event_lists = {assignment_id: events.get(assignment_id, []) for assignment_id in assignment_ids}
    stages = {
        assignment_id: _decision_stage(decision_events)
        for assignment_id, decision_events in event_lists.items()
    }
    return event_lists, stages


def _notify(db: Session, user_id: int, title: str, message: str) -> None:
    db.add(Notification(user_id=user_id, title=title[:180], message=message[:1000]))


def _sync_assignment_state(
    assignment: OptimizationAssignment,
    stage: DecisionStage,
    *,
    now: datetime,
    payload_status: str,
) -> None:
    if stage == "awaiting_student":
        assignment.general_state = "PENDIENTE_ESTUDIANTE"
        assignment.student_state = "PENDIENTE"
        assignment.company_state = "NO_HABILITADA"
        assignment.university_state = "PENDIENTE"
    elif stage == "awaiting_company":
        assignment.general_state = "PENDIENTE_EMPRESA"
        assignment.student_state = "ACEPTADA"
        assignment.company_state = "PENDIENTE"
        assignment.university_state = "PENDIENTE"
        assignment.student_response_at = now
    elif stage == "awaiting_university":
        assignment.general_state = "PENDIENTE_UNIVERSIDAD"
        assignment.student_state = "ACEPTADA"
        assignment.company_state = "ACEPTADA"
        assignment.university_state = "PENDIENTE"
        assignment.company_response_at = now
    elif stage == "confirmed":
        assignment.general_state = "CONFIRMADA"
        assignment.student_state = "ACEPTADA"
        assignment.company_state = "ACEPTADA"
        assignment.university_state = "CONFIRMADA"
        assignment.university_response_at = now
    elif stage == "rejected":
        assignment.general_state = (
            "RECHAZADA_ESTUDIANTE"
            if payload_status == "rejected" and assignment.student_state == "PENDIENTE"
            else "RECHAZADA_EMPRESA"
        )
        if assignment.student_state == "PENDIENTE":
            assignment.student_state = "RECHAZADA"
            assignment.student_response_at = now
        else:
            assignment.company_state = "RECHAZADA"
            assignment.company_response_at = now
        assignment.university_state = "PENDIENTE"
    elif stage == "observed":
        assignment.general_state = "OBSERVADA"
        assignment.university_state = "OBSERVADA"
        assignment.university_response_at = now
    elif stage == "denied":
        assignment.general_state = "DENEGADA_UNIVERSIDAD"
        assignment.university_state = "DENEGADA"
        assignment.university_response_at = now
    elif stage == "expired":
        assignment.general_state = "CANCELADA"
        assignment.university_state = "PENDIENTE"


def _latest_run_id(db: Session, call_id: int) -> int | None:
    return db.scalar(
        select(OptimizationRun.id)
        .where(OptimizationRun.call_id == call_id)
        .order_by(OptimizationRun.created_at.desc(), OptimizationRun.id.desc())
        .limit(1)
    )


def submit_assignment_decision(
    db: Session,
    assignment_id: int,
    payload: AssignmentDecisionCreate,
    *,
    actor: User,
) -> AssignmentDecisionResponse:
    assignment_reference = db.get(OptimizationAssignment, assignment_id)
    if assignment_reference is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Asignación no encontrada.",
        )
    reference_run = db.get(OptimizationRun, assignment_reference.run_id)
    if reference_run is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La asignación no está vinculada a una ejecución válida.",
        )
    call = db.scalar(
        select(Call)
        .where(Call.id == reference_run.call_id)
        .with_for_update()
    )
    if call is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La convocatoria de la asignación ya no está disponible.",
        )
    assignment = db.scalar(
        select(OptimizationAssignment)
        .where(OptimizationAssignment.id == assignment_id)
        .with_for_update()
    )
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Asignación no encontrada.",
        )
    run = reference_run
    if _latest_run_id(db, run.call_id) != run.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La propuesta pertenece a una ejecución histórica y ya no admite decisiones.",
        )

    _events_by_id, stages_by_id = load_decisions(db, [assignment.id])
    stage = stages_by_id[assignment.id]
    now = datetime.now(timezone.utc)
    if (
        stage in {"awaiting_student", "awaiting_company"}
        and assignment.response_deadline is not None
    ):
        deadline = assignment.response_deadline
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if deadline <= now:
            decision = AssignmentDecision(
                assignment_id=assignment.id,
                decided_by_user_id=actor.id,
                decision_role=None,
                status=AssignmentDecisionStatus.EXPIRED,
                notes="La propuesta venció sin una decisión dentro del plazo configurado.",
            )
            db.add(decision)
            target_stage: DecisionStage
            if stage == "awaiting_student":
                target_stage = "awaiting_company" if payload.status == "accepted" else "rejected"
            elif stage == "awaiting_company":
                target_stage = "awaiting_university" if payload.status == "accepted" else "rejected"
            elif payload.status == "institutionally_confirmed":
                target_stage = "confirmed"
            elif payload.status == "observed":
                target_stage = "observed"
            else:
                target_stage = "denied"

            db.add(
                ProposalTransition(
                    assignment_id=assignment.id,
                    from_state=assignment.general_state,
                    to_state={
                        "awaiting_student": "PENDIENTE_ESTUDIANTE",
                        "awaiting_company": "PENDIENTE_EMPRESA",
                        "awaiting_university": "PENDIENTE_UNIVERSIDAD",
                        "rejected": "RECHAZADA_ESTUDIANTE" if stage == "awaiting_student" else "RECHAZADA_EMPRESA",
                        "confirmed": "CONFIRMADA",
                        "observed": "OBSERVADA",
                        "denied": "DENEGADA_UNIVERSIDAD",
                    }[target_stage],
                    actor_role=decision_role,
                    actor_user_id=actor.id,
                    notes=payload.notes.strip() if payload.notes else None,
                )
            )
            _sync_assignment_state(
                assignment,
                target_stage,
                now=now,
                payload_status=payload.status,
            )
            if payload.notes:
                assignment.observations = payload.notes.strip()
            if target_stage == "rejected":
                assignment.rejection_reason = payload.notes.strip() if payload.notes else None
                company_id = vacancy.company_id
                existing_incident = db.scalar(
                    select(RejectionIncident.id).where(
                        RejectionIncident.assignment_id == assignment.id,
                        RejectionIncident.status.in_((
                            "PENDIENTE_REVISION",
                            "EN_EVALUACION",
                        )),
                    )
                )
                if existing_incident is None:
                    db.add(
                        RejectionIncident(
                            assignment_id=assignment.id,
                            call_id=call.id,
                            student_id=assignment.student_id,
                            vacancy_id=assignment.vacancy_id,
                            company_id=company_id,
                            source_run_id=assignment.run_id,
                            rejection_role=decision_role,
                            reason="Rechazo estudiantil" if stage == "awaiting_student" else "Rechazo empresarial",
                            notes=payload.notes.strip() if payload.notes else None,
                            status="PENDIENTE_REVISION",
                        )
                    )

            if stage == "awaiting_student" and payload.status == "accepted":
                company_user_ids = list(db.scalars(
                    select(CompanyUser.user_id).where(CompanyUser.company_id == vacancy.company_id)
                ))
                for user_id in company_user_ids:
                    _notify(
                        db,
                        user_id,
                        "Nueva propuesta aceptada por el estudiante",
                        f"El estudiante asignado aceptó la propuesta de la vacante {vacancy.title}.",
                    )
            if stage == "awaiting_student" and payload.status == "rejected":
                staff_ids = list(db.scalars(
                    select(User.id)
                    .join(user_roles, user_roles.c.user_id == User.id)
                    .join(Role, Role.id == user_roles.c.role_id)
                    .where(Role.name.in_({UserRole.ADMIN, UserRole.COORDINATOR}))
                ))
                for user_id in staff_ids:
                    _notify(
                        db,
                        user_id,
                        "Rechazo estudiantil registrado",
                        f"El estudiante rechazó la propuesta de la vacante {vacancy.title}.",
                    )
            if stage == "awaiting_company" and payload.status == "accepted":
                staff_ids = list(db.scalars(
                    select(User.id)
                    .join(user_roles, user_roles.c.user_id == User.id)
                    .join(Role, Role.id == user_roles.c.role_id)
                    .where(Role.name.in_({UserRole.ADMIN, UserRole.COORDINATOR}))
                ))
                for user_id in staff_ids:
                    _notify(
                        db,
                        user_id,
                        "Propuesta aceptada por la empresa",
                        f"La empresa aceptó al candidato para la vacante {vacancy.title}.",
                    )
            if stage == "awaiting_company" and payload.status == "rejected":
                staff_ids = list(db.scalars(
                    select(User.id)
                    .join(user_roles, user_roles.c.user_id == User.id)
                    .join(Role, Role.id == user_roles.c.role_id)
                    .where(Role.name.in_({UserRole.ADMIN, UserRole.COORDINATOR}))
                ))
                for user_id in staff_ids:
                    _notify(
                        db,
                        user_id,
                        "Rechazo empresarial registrado",
                        f"La empresa rechazó la propuesta de la vacante {vacancy.title}.",
                    )
            if stage == "awaiting_university":
                _notify(
                    db,
                    student.user_id if student.user_id is not None else actor.id,
                    "Resultado institucional de la propuesta",
                    f"La universidad registró: {payload.status}.",
                )
                company_user_ids = list(db.scalars(
                    select(CompanyUser.user_id).where(CompanyUser.company_id == vacancy.company_id)
                ))
                for user_id in company_user_ids:
                    _notify(
                        db,
                        user_id,
                        "Resultado institucional de la propuesta",
                        f"La universidad registró: {payload.status} para la vacante {vacancy.title}.",
                    )
            db.add(
                ProposalTransition(
                    assignment_id=assignment.id,
                    from_state=assignment.general_state,
                    to_state="CANCELADA",
                    actor_role="system",
                    actor_user_id=actor.id,
                    notes="Vencimiento automático de propuesta.",
                )
            )
            db.flush()
            assignment.general_state = "CANCELADA"
            db.add(
                AuditLog(
                    actor_user_id=actor.id,
                    action="assignment.expired",
                    entity_type="optimization_assignment",
                    entity_id=str(assignment.id),
                    details={"response_deadline": deadline.isoformat()},
                )
            )
            db.commit()
            events, stages = load_decisions(db, [assignment.id])
            return AssignmentDecisionResponse(
                assignment_id=assignment.id,
                decision_stage=stages[assignment.id],
                decisions=events[assignment.id],
            )
    actor_roles = {role.name for role in actor.roles}
    student = db.scalar(
        select(Student).where(Student.id == assignment.student_id).with_for_update()
    )
    vacancy = db.get(Vacancy, assignment.vacancy_id)
    if student is None or vacancy is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La asignación no tiene un perfil o una vacante válidos.",
        )

    if stage == "awaiting_student":
        if UserRole.STUDENT not in actor_roles or student.user_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo el estudiante asignado puede responder primero a esta propuesta.",
            )
        if payload.status not in {"accepted", "rejected"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="El estudiante solo puede aceptar o rechazar la propuesta.",
            )
        decision_role = UserRole.STUDENT.value
    elif stage == "awaiting_company":
        membership_id = db.scalar(
            select(CompanyUser.id)
            .where(
                CompanyUser.company_id == vacancy.company_id,
                CompanyUser.user_id == actor.id,
            )
            .with_for_update()
        )
        company = db.scalar(
            select(Company)
            .where(Company.id == vacancy.company_id)
            .with_for_update()
        )
        if (
            UserRole.COMPANY not in actor_roles
            or membership_id is None
            or company is None
            or not company.is_active
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo una cuenta autorizada de la empresa de la vacante puede responder.",
            )
        if payload.status not in {"accepted", "rejected"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La empresa solo puede aceptar o rechazar la propuesta.",
            )
        decision_role = UserRole.COMPANY.value
    elif stage == "awaiting_university":
        if not actor_roles.intersection(STAFF_ROLES):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="La confirmación final corresponde al personal universitario.",
            )
        if payload.status not in {"institutionally_confirmed", "observed", "denied"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="La respuesta universitaria debe ser confirmar, observar o denegar.",
            )
        if payload.status in {"observed", "denied"} and not (payload.notes and payload.notes.strip()):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Debe registrar una justificación para observar o denegar.",
            )
        if payload.status == "institutionally_confirmed":
            confirmed_count = db.scalar(
                select(func.count(OptimizationAssignment.id))
                .join(AssignmentDecision, AssignmentDecision.assignment_id == OptimizationAssignment.id)
                .where(
                    OptimizationAssignment.vacancy_id == vacancy.id,
                    AssignmentDecision.status == AssignmentDecisionStatus.INSTITUTIONALLY_CONFIRMED,
                    OptimizationAssignment.id != assignment.id,
                )
            ) or 0
            if confirmed_count >= vacancy.capacity:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="La vacante ya alcanzó su capacidad confirmada.",
                )
        if payload.status == "institutionally_confirmed":
            decision_role = "university"
        elif payload.status == "observed":
            decision_role = "university"
        else:
            decision_role = "university"
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La propuesta ya fue rechazada o confirmada y no admite más decisiones.",
        )

    decision = AssignmentDecision(
        assignment_id=assignment.id,
        decided_by_user_id=actor.id,
        decision_role=decision_role,
        status=AssignmentDecisionStatus(payload.status),
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(decision)
    db.add(
        AuditLog(
            actor_user_id=actor.id,
            action=f"assignment.{decision_role}.{payload.status}",
            entity_type="optimization_assignment",
            entity_id=str(assignment.id),
            details={"notes_present": bool(payload.notes and payload.notes.strip())},
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar la decisión de asignación.",
        ) from exc
    db.refresh(decision)
    event_lists, stages = load_decisions(db, [assignment.id])
    return AssignmentDecisionResponse(
        assignment_id=assignment.id,
        decision_stage=stages[assignment.id],
        decisions=event_lists[assignment.id],
    )


def list_rejection_incidents(
    db: Session,
    *,
    limit: int,
    offset: int,
) -> dict:
    statement = select(RejectionIncident).order_by(
        RejectionIncident.created_at.desc(),
        RejectionIncident.id.desc(),
    )
    total = db.scalar(select(func.count(RejectionIncident.id))) or 0
    incidents = list(db.scalars(statement.limit(limit).offset(offset)))
    items = []
    for incident in incidents:
        items.append({
            "incident_id": incident.id,
            "assignment_id": incident.assignment_id,
            "call_id": incident.call_id,
            "student_id": incident.student_id,
            "vacancy_id": incident.vacancy_id,
            "company_id": incident.company_id,
            "source_run_id": incident.source_run_id,
            "rejection_role": incident.rejection_role,
            "reason": incident.reason,
            "notes": incident.notes,
            "status": incident.status,
            "reviewed_at": incident.reviewed_at,
            "resolution": incident.resolution,
            "created_at": incident.created_at,
        })
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def list_company_assignments(
    db: Session,
    *,
    actor: User,
    limit: int,
    offset: int,
) -> CompanyAssignmentsPage:
    latest_run = aliased(OptimizationRun)
    latest_run_id = (
        select(OptimizationRun.id)
        .where(OptimizationRun.call_id == latest_run.call_id)
        .order_by(OptimizationRun.created_at.desc(), OptimizationRun.id.desc())
        .limit(1)
        .correlate(latest_run)
        .scalar_subquery()
    )
    student_accepted = exists(
        select(AssignmentDecision.id).where(
            AssignmentDecision.assignment_id == OptimizationAssignment.id,
            AssignmentDecision.decision_role == UserRole.STUDENT.value,
            AssignmentDecision.status == AssignmentDecisionStatus.ACCEPTED,
        )
    )
    base = (
        select(OptimizationAssignment.id)
        .join(latest_run, OptimizationAssignment.run_id == latest_run.id)
        .join(Vacancy, Vacancy.id == OptimizationAssignment.vacancy_id)
        .join(Company, Company.id == Vacancy.company_id)
        .join(CompanyUser, CompanyUser.company_id == Company.id)
        .where(
            latest_run.id == latest_run_id,
            CompanyUser.user_id == actor.id,
            Company.is_active.is_(True),
            student_accepted,
        )
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    assignment_ids = list(
        db.scalars(
            base.order_by(OptimizationAssignment.created_at.desc(), OptimizationAssignment.id)
            .limit(limit)
            .offset(offset)
        )
    )
    if not assignment_ids:
        return CompanyAssignmentsPage(items=[], total=total, limit=limit, offset=offset)

    rows = db.execute(
        select(
            OptimizationAssignment,
            Call,
            Student,
            Career,
            Vacancy,
            Company,
        )
        .join(OptimizationRun, OptimizationRun.id == OptimizationAssignment.run_id)
        .join(Call, Call.id == OptimizationRun.call_id)
        .join(Student, Student.id == OptimizationAssignment.student_id)
        .join(Career, Career.id == Student.career_id)
        .join(Vacancy, Vacancy.id == OptimizationAssignment.vacancy_id)
        .join(Company, Company.id == Vacancy.company_id)
        .where(OptimizationAssignment.id.in_(assignment_ids))
    ).all()
    event_lists, stages = load_decisions(db, assignment_ids)
    rows_by_id = {
        assignment.id: (assignment, call, student, career, vacancy, company)
        for assignment, call, student, career, vacancy, company in rows
    }
    items = []
    for assignment_id in assignment_ids:
        assignment, call, student, career, vacancy, _company = rows_by_id[assignment_id]
        items.append(
            CompanyAssignmentResponse(
                assignment_id=assignment.id,
                call_name=call.name,
                academic_period=call.academic_period,
                student_code=student.code,
                student_name=" ".join(
                    part for part in (student.first_name, student.last_name) if part
                )
                or None,
                career_name=career.name,
                vacancy_title=vacancy.title,
                compatibility_score=assignment.compatibility_score,
                explanation=assignment.explanation or "",
                decision_stage=stages[assignment.id],
                decisions=event_lists[assignment.id],
            )
        )
    return CompanyAssignmentsPage(items=items, total=total, limit=limit, offset=offset)
