from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.calls import Call, call_students
from app.models.catalog import Career
from app.models.enums import CallStatus, ValidationStatus
from app.models.identity import User
from app.models.optimization import OptimizationAssignment, OptimizationRun
from app.models.participation import (
    Company,
    Student,
    StudentCompetency,
    StudentEvidence,
    Vacancy,
)
from app.schemas.academic import (
    CompetencyResponse,
    StudentCompetencyCreate,
    StudentCompetencyResponse,
    StudentEvidenceResponse,
    StudentResponse,
    StudentSelfCompetencyCreate,
    StudentSelfProfileUpdate,
    StudentSelfCompetencyUpdate,
)
from app.schemas.portal import (
    StudentPortalCall,
    StudentPortalProposal,
    StudentPortalResponse,
)
from app.services.assignment_decisions import load_decisions
from app.services.academic import (
    _audit,
    _commit,
    add_student_competency,
    list_competencies,
    list_student_competencies,
)


def _competency_response(item) -> StudentCompetencyResponse:
    assessment, competency, evidence = item
    return StudentCompetencyResponse(
        id=assessment.id,
        competency_id=competency.id,
        competency_code=competency.code,
        competency_name=competency.name,
        category=competency.category,
        score=assessment.score,
        source=assessment.source,
        validation_status=assessment.validation_status,
        assessed_at=assessment.assessed_at,
        evidence=[
            StudentEvidenceResponse(
                id=record.id,
                evidence_type=record.evidence_type,
                description=record.description,
                uri=record.uri,
                validation_status=record.validation_status,
            )
            for record in evidence
        ],
    )


def get_student_portal(db: Session, *, actor: User) -> StudentPortalResponse:
    student = db.scalar(select(Student).where(Student.user_id == actor.id))
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Su cuenta todavía no está vinculada a un perfil estudiantil. Contacte a la universidad.",
        )
    career = db.get(Career, student.career_id)
    if career is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="El perfil estudiantil tiene una carrera inválida.",
        )

    profile = StudentResponse(
        id=student.id,
        code=student.code,
        career_id=student.career_id,
        career_name=career.name,
        first_name=student.first_name,
        last_name=student.last_name,
        email=student.email,
        professional_summary=student.professional_summary,
        semester=student.semester,
        academic_status=student.academic_status,
        weighted_average=student.weighted_average,
        credits_approved=student.credits_approved,
        is_eligible=student.is_eligible,
        availability_hours_per_week=student.availability_hours_per_week,
        preferred_modality=student.preferred_modality,
        has_portal_account=True,
    )
    competencies = [
        _competency_response(item)
        for item in list_student_competencies(db, student.id)
    ]
    calls = list(
        db.scalars(
            select(Call)
            .join(call_students, call_students.c.call_id == Call.id)
            .where(
                call_students.c.student_id == student.id,
                Call.status != CallStatus.DRAFT,
            )
            .order_by(Call.opens_on.desc(), Call.id.desc())
        )
    )
    call_ids = [call.id for call in calls]
    latest_run_by_call: dict[int, OptimizationRun] = {}
    if call_ids:
        optimization_runs = db.scalars(
            select(OptimizationRun)
            .where(OptimizationRun.call_id.in_(call_ids))
            .order_by(OptimizationRun.created_at.desc(), OptimizationRun.id.desc())
        )
        for run in optimization_runs:
            latest_run_by_call.setdefault(run.call_id, run)

    proposal_by_run: dict[int, StudentPortalProposal] = {}
    run_ids = [run.id for run in latest_run_by_call.values()]
    if run_ids:
        assignment_rows = list(db.execute(
            select(OptimizationAssignment, Vacancy, Company)
            .join(Vacancy, Vacancy.id == OptimizationAssignment.vacancy_id)
            .join(Company, Company.id == Vacancy.company_id)
            .where(
                OptimizationAssignment.run_id.in_(run_ids),
                OptimizationAssignment.student_id == student.id,
            )
        ))
        events_by_assignment, stages_by_assignment = load_decisions(
            db, [assignment.id for assignment, _vacancy, _company in assignment_rows]
        )
        runs_by_id = {run.id: run for run in latest_run_by_call.values()}
        for assignment, vacancy, company in assignment_rows:
            run = runs_by_id[assignment.run_id]
            try:
                matching_run_id = int(assignment.eligibility_snapshot["matching_run_id"])
            except (KeyError, TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"La asignación {assignment.id} no tiene una ejecución de matching válida.",
                ) from exc
            proposal_by_run[run.id] = StudentPortalProposal(
                assignment_id=assignment.id,
                optimization_run_id=run.id,
                optimization_status=run.status,
                vacancy_title=vacancy.title,
                company_name=company.commercial_name,
                compatibility_score=assignment.compatibility_score,
                matching_run_id=matching_run_id,
                explanation=assignment.explanation,
                decision_stage=stages_by_assignment[assignment.id],
                decisions=events_by_assignment[assignment.id],
                general_state=assignment.general_state,
                student_state=assignment.student_state,
                company_state=assignment.company_state,
                university_state=assignment.university_state,
                response_deadline=assignment.response_deadline,
            )

    call_results = [
        StudentPortalCall(
            call_id=call.id,
            call_name=call.name,
            academic_period=call.academic_period,
            status=call.status,
            optimization_run_id=(
                latest_run_by_call[call.id].id if call.id in latest_run_by_call else None
            ),
            optimization_status=(
                latest_run_by_call[call.id].status if call.id in latest_run_by_call else None
            ),
            proposal=(
                proposal_by_run.get(latest_run_by_call[call.id].id)
                if call.id in latest_run_by_call
                else None
            ),
        )
        for call in calls
    ]
    return StudentPortalResponse(
        profile=profile,
        competencies=competencies,
        calls=call_results,
        generated_at=datetime.now(timezone.utc),
    )


def update_student_profile(
    db: Session,
    *,
    actor: User,
    payload: StudentSelfProfileUpdate,
) -> Student:
    student = db.scalar(
        select(Student).where(Student.user_id == actor.id).with_for_update()
    )
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Su cuenta todavía no está vinculada a un perfil estudiantil.",
        )
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("email") is not None:
        changes["email"] = str(changes["email"])
    for field, value in changes.items():
        setattr(student, field, value)
    if changes:
        _audit(
            db,
            actor=actor,
            action="student.self_profile_updated",
            entity_type="student",
            entity_id=student.id,
            changed_fields=list(changes),
        )
        _commit(db, "el perfil profesional")
    db.refresh(student)
    return student


def list_available_competencies(db: Session) -> list[CompetencyResponse]:
    items, _total = list_competencies(
        db,
        limit=100,
        offset=0,
        search=None,
        category=None,
        active_only=True,
    )
    return [CompetencyResponse.model_validate(item, from_attributes=True) for item in items]


def submit_student_competency(
    db: Session,
    *,
    actor: User,
    payload: StudentSelfCompetencyCreate,
) -> StudentCompetencyResponse:
    student = db.scalar(select(Student).where(Student.user_id == actor.id))
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Su cuenta todavía no está vinculada a un perfil estudiantil.",
        )
    assessment = add_student_competency(
        db,
        student.id,
        StudentCompetencyCreate(
            competency_id=payload.competency_id,
            score=payload.score,
            source="student_self_report",
            assessed_at=payload.assessed_at,
            evidence_type=payload.evidence_type,
            evidence_description=payload.evidence_description,
            evidence_uri=payload.evidence_uri,
        ),
        actor=actor,
    )
    matching = next(
        item for item in list_student_competencies(db, student.id)
        if item[0].id == assessment.id
    )
    return _competency_response(matching)


def update_student_competency(
    db: Session,
    *,
    actor: User,
    assessment_id: int,
    payload: StudentSelfCompetencyUpdate,
) -> StudentCompetencyResponse:
    student = db.scalar(select(Student).where(Student.user_id == actor.id))
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Su cuenta todavía no está vinculada a un perfil estudiantil.",
        )
    assessment = db.scalar(
        select(StudentCompetency)
        .where(
            StudentCompetency.id == assessment_id,
            StudentCompetency.student_id == student.id,
        )
        .with_for_update()
    )
    if assessment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La competencia no existe en su perfil.",
        )
    if assessment.validation_status != ValidationStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo puede editar competencias pendientes de revisión.",
        )
    if assessment.source != "student_self_report":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo puede editar declaraciones enviadas desde su portal.",
        )
    assessment.score = payload.score
    assessment.assessed_at = payload.assessed_at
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
        action="student_competency.self_updated",
        entity_type="student_competency",
        entity_id=assessment.id,
        changed_fields=["score", "assessed_at", "evidence"],
    )
    _commit(db, "la competencia")
    matching = next(
        item for item in list_student_competencies(db, student.id)
        if item[0].id == assessment.id
    )
    return _competency_response(matching)
