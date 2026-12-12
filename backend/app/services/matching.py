from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.calls import Call
from app.models.catalog import Career
from app.models.enums import AcademicStatus, CallStatus, ValidationStatus, VacancyStatus
from app.models.identity import User
from app.models.optimization import AuditLog, MatchingRun
from app.models.participation import (
    Company,
    Student,
    StudentCompetency,
    StudentEvidence,
    Vacancy,
    VacancyCompetency,
)
from app.schemas.matching import (
    EligibilityStatus,
    MatchReason,
    MatchingRequest,
    MatchingResponse,
    MatchingRunSummary,
    SkillMatchScore,
    StudentMatch,
)
from app.services.compatibility import calculate_weighted_compatibility

ZERO = Decimal("0")
HUNDRED = Decimal("100")


def _not_found(entity: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} no encontrado.")


def _add_reason(reasons: list[MatchReason], code: str, message: str) -> None:
    reasons.append(MatchReason(code=code, message=message))


def calculate_matches(
    db: Session,
    call_id: int,
    payload: MatchingRequest,
    *,
    actor: User,
) -> MatchingResponse:
    call = db.scalar(
        select(Call)
        .options(selectinload(Call.students), selectinload(Call.vacancies))
        .where(Call.id == call_id)
    )
    if call is None:
        raise _not_found("Convocatoria")
    if call.status not in {CallStatus.OPEN, CallStatus.EVALUATION}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se pueden calcular compatibilidades para una convocatoria abierta o en evaluación.",
        )

    vacancy = db.scalar(
        select(Vacancy)
        .options(
            selectinload(Vacancy.careers),
            selectinload(Vacancy.competency_requirements).selectinload(VacancyCompetency.competency),
            selectinload(Vacancy.requirements),
        )
        .where(Vacancy.id == payload.vacancy_id)
    )
    if vacancy is None or all(item.id != vacancy.id for item in call.vacancies):
        raise _not_found("Vacante de la convocatoria")
    if vacancy.status != VacancyStatus.OPEN or not vacancy.company.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La vacante debe continuar publicada y pertenecer a una empresa activa para calcular compatibilidades.",
        )

    competencies = sorted(
        vacancy.competency_requirements,
        key=lambda item: (item.competency.name.casefold(), item.competency_id),
    )
    total_weight = sum((item.weight for item in competencies), start=ZERO)
    if not competencies or total_weight != Decimal("1"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La vacante no tiene una matriz de competencias válida con ponderaciones que sumen 100 %.",
        )

    students = sorted(call.students, key=lambda item: (item.code.casefold(), item.id))
    student_ids = [student.id for student in students]
    competency_ids = [item.competency_id for item in competencies]
    career_names = {
        career.id: career.name
        for career in db.scalars(
            select(Career).where(Career.id.in_({student.career_id for student in students}))
        )
    } if students else {}
    active_career_ids = set(
        db.scalars(
            select(Career.id).where(
                Career.id.in_({student.career_id for student in students}),
                Career.is_active.is_(True),
            )
        )
    ) if students else set()

    evidence_exists = exists(
        select(StudentEvidence.id).where(
            StudentEvidence.student_competency_id == StudentCompetency.id,
            StudentEvidence.validation_status == ValidationStatus.VERIFIED,
        )
    )
    assessments = {
        (student_id, competency_id): (score, validation_status, has_verified_evidence)
        for student_id, competency_id, score, validation_status, has_verified_evidence in db.execute(
            select(
                StudentCompetency.student_id,
                StudentCompetency.competency_id,
                StudentCompetency.score,
                StudentCompetency.validation_status,
                evidence_exists,
            ).where(
                StudentCompetency.student_id.in_(student_ids),
                StudentCompetency.competency_id.in_(competency_ids),
            )
        )
    } if student_ids and competency_ids else {}

    accepted_career_ids = {career.id for career in vacancy.careers}
    mandatory_requirements = [item for item in vacancy.requirements if item.is_mandatory]
    result_rows: list[StudentMatch] = []

    for student in students:
        reasons: list[MatchReason] = []
        hard_fail = False
        review_required = False
        career_name = career_names.get(student.career_id, "Carrera no disponible")
        student_assessments = {
            requirement.competency_id: assessments.get(
                (student.id, requirement.competency_id)
            )
            for requirement in competencies
        }

        if student.academic_status != AcademicStatus.ACTIVE or student.career_id not in active_career_ids:
            hard_fail = True
            _add_reason(
                reasons,
                "student_inactive",
                "El estudiante o su carrera no se encuentran activos.",
            )
        if student.career_id not in accepted_career_ids:
            hard_fail = True
            _add_reason(reasons, "career_not_accepted", "La vacante no acepta la carrera del estudiante.")
        if vacancy.minimum_semester is not None and student.semester < vacancy.minimum_semester:
            hard_fail = True
            _add_reason(
                reasons,
                "semester_below_minimum",
                f"El semestre ({student.semester}) no alcanza el mínimo requerido ({vacancy.minimum_semester}).",
            )
        if vacancy.minimum_average is not None:
            if student.weighted_average is None:
                review_required = True
                _add_reason(
                    reasons,
                    "average_missing",
                    "No hay promedio académico registrado para verificar el mínimo solicitado.",
                )
            elif student.weighted_average < vacancy.minimum_average:
                hard_fail = True
                _add_reason(
                    reasons,
                    "average_below_minimum",
                    f"El promedio ({student.weighted_average}) es inferior al mínimo ({vacancy.minimum_average}).",
                )

        if vacancy.experience_required:
            review_required = True
            _add_reason(
                reasons,
                "experience_manual_review",
                "La vacante solicita experiencia, pero el perfil estudiantil no registra experiencia verificable.",
            )
        if vacancy.schedule:
            review_required = True
            _add_reason(
                reasons,
                "schedule_manual_review",
                "El horario de la vacante es texto libre y no puede compararse de forma confiable con la disponibilidad semanal registrada.",
            )
        for requirement in mandatory_requirements:
            review_required = True
            _add_reason(
                reasons,
                "manual_requirement",
                f"Requiere revisión manual: {requirement.description}",
            )

        grouped_competencies: dict[str, list[VacancyCompetency]] = {}
        student_skill_scores: list[SkillMatchScore] = []

        for requirement in competencies:
            assessment = assessments.get((student.id, requirement.competency_id))
            raw_score, validation_status, has_verified_evidence = (
                assessment if assessment is not None else (None, None, False)
            )
            verified = (
                validation_status == ValidationStatus.VERIFIED
                and raw_score is not None
                and has_verified_evidence
            )
            score = raw_score if verified else None
            reported_status = (
                validation_status.value if validation_status is not None else None
            )
            if validation_status == ValidationStatus.VERIFIED and not has_verified_evidence:
                reported_status = "evidence_missing"
            student_skill_scores.append(
                SkillMatchScore(
                    competency_id=requirement.competency_id,
                    competency_name=requirement.competency.name,
                    score=score,
                    weight_percent=requirement.weight * HUNDRED,
                    minimum_score=requirement.minimum_score,
                    validation_status=reported_status,
                    alternative_group=requirement.alternative_group,
                )
            )
            if requirement.alternative_group:
                grouped_competencies.setdefault(requirement.alternative_group, []).append(requirement)

            if not requirement.is_mandatory:
                continue
            if requirement.alternative_group:
                continue
            if verified and score >= requirement.minimum_score:
                continue
            if validation_status == ValidationStatus.REJECTED:
                hard_fail = True
                _add_reason(
                    reasons,
                    "mandatory_competency_rejected",
                    f"La competencia obligatoria «{requirement.competency.name}» fue rechazada.",
                )
            elif verified:
                hard_fail = True
                _add_reason(
                    reasons,
                    "mandatory_competency_below_minimum",
                    f"La puntuación verificada en «{requirement.competency.name}» no alcanza el mínimo ({requirement.minimum_score}).",
                )
            else:
                review_required = True
                _add_reason(
                    reasons,
                    "mandatory_competency_unverified",
                    f"La competencia obligatoria «{requirement.competency.name}» no tiene una evaluación verificada.",
                )

        for group_name, group in grouped_competencies.items():
            verified_members = [
                (requirement, assessments.get((student.id, requirement.competency_id)))
                for requirement in group
            ]
            passing = [
                assessment[0]
                for requirement, assessment in verified_members
                if assessment is not None
                and assessment[1] == ValidationStatus.VERIFIED
                and assessment[0] is not None
                and assessment[2]
                and assessment[0] >= requirement.minimum_score
            ]
            if passing:
                continue
            has_unverified_option = any(
                assessment is None
                or assessment[1] in {None, ValidationStatus.PENDING}
                or (assessment[1] == ValidationStatus.VERIFIED and not assessment[2])
                for _requirement, assessment in verified_members
            )
            if has_unverified_option:
                review_required = True
                _add_reason(
                    reasons,
                    "alternative_group_unverified",
                    f"El grupo alternativo «{group_name}» requiere al menos una opción verificada que alcance su mínimo.",
                )
            else:
                hard_fail = True
                _add_reason(
                    reasons,
                    "alternative_group_not_met",
                    f"Ninguna opción del grupo alternativo «{group_name}» alcanza el mínimo requerido.",
                )

        score, _matched, _missing, _hard_fail, _review_required, _provisional = (
            calculate_weighted_compatibility(competencies, student_assessments)
        )
        if hard_fail:
            eligibility_status: EligibilityStatus = "ineligible"
        elif review_required:
            eligibility_status = "review_required"
        else:
            eligibility_status = "eligible"
        if not reasons:
            _add_reason(reasons, "requirements_met", "Cumple los criterios verificables de esta vacante.")

        result_rows.append(
            StudentMatch(
                student_id=student.id,
                code=student.code,
                name=" ".join(
                    part for part in (student.first_name, student.last_name) if part
                ) or student.code,
                career_name=career_name,
                semester=student.semester,
                weighted_average=student.weighted_average,
                compatibility_score=score,
                eligibility_status=eligibility_status,
                reasons=reasons,
                skill_scores=student_skill_scores,
            )
        )

    priority = {"eligible": 0, "review_required": 1, "ineligible": 2}
    result_rows.sort(
        key=lambda item: (
            priority[item.eligibility_status],
            -item.compatibility_score,
            item.code.casefold(),
            item.student_id,
        )
    )
    eligible_count = sum(item.eligibility_status == "eligible" for item in result_rows)
    review_count = sum(item.eligibility_status == "review_required" for item in result_rows)
    report = MatchingResponse(
        call_id=call.id,
        call_name=call.name,
        vacancy_id=vacancy.id,
        vacancy_title=vacancy.title,
        company_name=vacancy.company.commercial_name,
        algorithm="deterministic_compatibility_v1",
        computed_at=datetime.now(timezone.utc),
        evaluated_students=len(result_rows),
        eligible_count=eligible_count,
        review_required_count=review_count,
        ineligible_count=len(result_rows) - eligible_count - review_count,
        results=result_rows,
    )
    run = MatchingRun(
        call_id=call.id,
        vacancy_id=vacancy.id,
        requested_by_user_id=actor.id,
        algorithm=report.algorithm,
        evaluated_students=report.evaluated_students,
        eligible_count=report.eligible_count,
        review_required_count=report.review_required_count,
        ineligible_count=report.ineligible_count,
        results_snapshot=report.model_dump(mode="json"),
    )
    db.add(run)
    try:
        db.flush()
        report.run_id = run.id
        run.results_snapshot = report.model_dump(mode="json", exclude={"run_id"})
        db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="matching.calculated",
                entity_type="matching_run",
                entity_id=str(run.id),
                details={"call_id": call.id, "vacancy_id": vacancy.id},
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar el resultado del matching.",
        ) from exc
    return report


def list_matching_runs(
    db: Session,
    call_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[MatchingRunSummary], int]:
    if db.get(Call, call_id) is None:
        raise _not_found("Convocatoria")
    statement = (
        select(MatchingRun, Call.name, Vacancy.title, Company.commercial_name)
        .join(Call, Call.id == MatchingRun.call_id)
        .join(Vacancy, Vacancy.id == MatchingRun.vacancy_id)
        .join(Company, Company.id == Vacancy.company_id)
        .where(MatchingRun.call_id == call_id)
    )
    rows = list(
        db.execute(
            statement.order_by(MatchingRun.created_at.desc(), MatchingRun.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    total = db.scalar(
        select(func.count(MatchingRun.id)).where(MatchingRun.call_id == call_id)
    ) or 0
    summaries = [
        MatchingRunSummary(
            run_id=run.id,
            call_id=run.call_id,
            vacancy_id=run.vacancy_id,
            call_name=call_name,
            vacancy_title=vacancy_title,
            company_name=company_name,
            algorithm=run.algorithm,
            computed_at=run.created_at,
            evaluated_students=run.evaluated_students,
            eligible_count=run.eligible_count,
            review_required_count=run.review_required_count,
            ineligible_count=run.ineligible_count,
        )
        for run, call_name, vacancy_title, company_name in rows
    ]
    return summaries, total


def get_matching_run(db: Session, run_id: int) -> MatchingResponse:
    run = db.get(MatchingRun, run_id)
    if run is None:
        raise _not_found("Ejecución de matching")
    report = MatchingResponse.model_validate(run.results_snapshot)
    report.run_id = run.id
    return report
