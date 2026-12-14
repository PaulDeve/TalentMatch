from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models.catalog import Career
from app.models.enums import AcademicStatus, ValidationStatus
from app.models.participation import (
    Student,
    StudentCompetency,
    StudentEvidence,
    Vacancy,
    VacancyCompetency,
)

ZERO = Decimal("0")
HUNDRED = Decimal("100")
PROVISIONAL_SOURCES = frozenset(
    {"student_self_report", "Equivalencia operativa por nivel"}
)


def calculate_weighted_compatibility(
    requirements: list[VacancyCompetency],
    assessments: dict[
        int,
        tuple[Decimal | None, ValidationStatus | None, bool]
        | tuple[Decimal | None, ValidationStatus | None, bool, str | None]
        | None,
    ],
) -> tuple[Decimal, list[str], list[str], bool, bool, bool]:
    total_weight = sum((item.weight for item in requirements), start=ZERO)
    if total_weight <= ZERO:
        return ZERO, [], [], False, False, False

    weighted_score = ZERO
    matched: list[str] = []
    missing: list[str] = []
    hard_fail = False
    review_required = False
    provisional = False
    grouped: dict[str, list] = {}

    for requirement in requirements:
        assessment = assessments.get(requirement.competency_id)
        verified = (
            assessment is not None
            and assessment[1] == ValidationStatus.VERIFIED
            and assessment[0] is not None
            and assessment[2]
        )
        provisional_assessment = (
            assessment is not None
            and assessment[0] is not None
            and assessment[1] == ValidationStatus.PENDING
            and assessment[-1] in PROVISIONAL_SOURCES
        )
        if requirement.alternative_group:
            grouped.setdefault(requirement.alternative_group, []).append(requirement)
            continue
        if verified:
            score = assessment[0]
            weighted_score += score * requirement.weight
            if score >= requirement.minimum_score:
                matched.append(requirement.competency.name)
            else:
                missing.append(requirement.competency.name)
                if requirement.is_mandatory:
                    hard_fail = True
        else:
            if provisional_assessment:
                weighted_score += assessment[0] * requirement.weight
                provisional = True
            if requirement.is_mandatory:
                missing.append(requirement.competency.name)
                if assessment is not None and assessment[1] == ValidationStatus.REJECTED:
                    hard_fail = True
                else:
                    review_required = True

    for group_requirements in grouped.values():
        scored = []
        passing = []
        provisional_scores = []
        for requirement in group_requirements:
            assessment = assessments.get(requirement.competency_id)
            if (
                assessment is not None
                and assessment[1] == ValidationStatus.VERIFIED
                and assessment[0] is not None
                and assessment[2]
            ):
                scored.append((requirement, assessment[0]))
                if assessment[0] >= requirement.minimum_score:
                    passing.append(requirement)
            elif (
                assessment is not None
                and assessment[1] == ValidationStatus.PENDING
                and assessment[0] is not None
                and assessment[-1] in PROVISIONAL_SOURCES
            ):
                provisional_scores.append((requirement, assessment[0]))
        if not passing and provisional_scores:
            scored.extend(provisional_scores)
            provisional = True
        scored_weight = sum(
            (requirement.weight for requirement, _score in scored),
            start=ZERO,
        )
        if scored_weight:
            group_average = sum(
                (score * requirement.weight for requirement, score in scored),
                start=ZERO,
            ) / scored_weight
            weighted_score += group_average * sum(
                (requirement.weight for requirement in group_requirements),
                start=ZERO,
            )
        if passing:
            matched.extend(requirement.competency.name for requirement in passing)
        else:
            missing.extend(
                requirement.competency.name for requirement in group_requirements
            )
            has_unverified_option = any(
                assessment is None
                or assessment[1] in {None, ValidationStatus.PENDING}
                or (
                    assessment[1] == ValidationStatus.VERIFIED
                    and not assessment[2]
                )
                for assessment in (
                    assessments.get(item.competency_id)
                    for item in group_requirements
                )
            )
            if has_unverified_option:
                review_required = True
            elif any(item.is_mandatory for item in group_requirements):
                hard_fail = True

    score = (weighted_score / total_weight).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    return (
        min(HUNDRED, max(ZERO, score)),
        matched,
        missing,
        hard_fail,
        review_required,
        provisional,
    )


def calculate_student_vacancy_match(
    db: Session,
    student: Student,
    vacancy: Vacancy,
) -> dict:
    career_match = vacancy.id != 0 and any(
        career.id == student.career_id for career in vacancy.careers
    )
    hard_fail = not career_match or student.academic_status != AcademicStatus.ACTIVE
    review_required = False
    reasons: list[str] = []
    if career_match:
        reasons.append("La carrera del estudiante es compatible con la oportunidad.")
    else:
        reasons.append("La carrera profesional no está admitida por la oportunidad.")
    if student.academic_status != AcademicStatus.ACTIVE:
        reasons.append("El estado académico del estudiante no está activo.")
    career = db.get(Career, student.career_id)
    if career is None or not career.is_active:
        hard_fail = True
        reasons.append("La carrera profesional del estudiante no está activa.")

    if vacancy.minimum_semester is not None:
        if student.semester < vacancy.minimum_semester:
            hard_fail = True
            reasons.append(
                f"El semestre {student.semester} está por debajo del mínimo {vacancy.minimum_semester}."
            )
        else:
            reasons.append("Cumple el semestre mínimo.")

    if vacancy.minimum_average is not None:
        if student.weighted_average is None:
            review_required = True
            reasons.append("El promedio académico todavía no está registrado.")
        elif student.weighted_average < vacancy.minimum_average:
            hard_fail = True
            reasons.append(
                f"El promedio {student.weighted_average} está por debajo del mínimo {vacancy.minimum_average}."
            )
        else:
            reasons.append("Cumple el promedio mínimo.")

    requirements = sorted(
        vacancy.competency_requirements,
        key=lambda item: (item.competency.name.casefold(), item.competency_id),
    )
    evidence_verified = exists(
        select(StudentEvidence.id).where(
            StudentEvidence.student_competency_id == StudentCompetency.id,
            StudentEvidence.validation_status == ValidationStatus.VERIFIED,
        )
    )

    assessments = {
        competency_id: (score, validation_status, has_evidence, source)
        for competency_id, score, validation_status, has_evidence, source in db.execute(
            select(
                StudentCompetency.competency_id,
                StudentCompetency.score,
                StudentCompetency.validation_status,
                evidence_verified,
                StudentCompetency.source,
            ).where(StudentCompetency.student_id == student.id)
        )
    }

    (
        score,
        matched,
        missing,
        competency_hard_fail,
        competency_review_required,
        provisional,
    ) = (
        calculate_weighted_compatibility(requirements, assessments)
    )
    hard_fail = hard_fail or competency_hard_fail
    review_required = review_required or competency_review_required
    if vacancy.experience_required:
        review_required = True
        reasons.append("La experiencia requerida necesita revisión manual.")
    if vacancy.schedule:
        review_required = True
        reasons.append("La compatibilidad horaria requiere revisión manual.")
    mandatory_requirements = [
        requirement for requirement in vacancy.requirements if requirement.is_mandatory
    ]
    if mandatory_requirements:
        review_required = True
        reasons.extend(
            f"Requiere revisión manual: {requirement.description}"
            for requirement in mandatory_requirements
        )
    if hard_fail:
        eligibility_status = "ineligible"
    elif review_required:
        eligibility_status = "review_required"
    else:
        eligibility_status = "eligible"
    eligible = eligibility_status == "eligible"
    if eligibility_status == "eligible":
        reasons.append("Cumple los requisitos obligatorios verificables.")
    elif eligibility_status == "review_required":
        reasons.append("Hay requisitos pendientes de verificación.")
    else:
        reasons.append("No cumple al menos un requisito obligatoria o académico.")
    if provisional:
        reasons.append(
            "La compatibilidad es provisional porque algunas competencias todavía "
            "no están verificadas."
        )

    return {
        "compatibility_score": score,
        "eligible": eligible,
        "eligibility_status": eligibility_status,
        "provisional": provisional,
        "matched": matched,
        "missing": missing,
        "reasons": reasons,
    }
