from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.calls import Call
from app.models.optimization import MatchingRun, OptimizationAssignment, OptimizationRun
from app.models.participation import Student, Vacancy
from app.schemas.analytics import (
    AnalyticsAssignment,
    CallAnalyticsResponse,
    CompatibilityBucket,
    OptimizationAnalytics,
    VacancyAnalytics,
)

ZERO = Decimal("0")
BUCKETS = (
    ("0–59", 0, 59),
    ("60–69", 60, 69),
    ("70–79", 70, 79),
    ("80–89", 80, 89),
    ("90–100", 90, 100),
)


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Convocatoria no encontrada.",
    )


def _read_matching_scores(run: MatchingRun) -> tuple[list[Decimal], Counter[str]]:
    snapshot_results = run.results_snapshot.get("results")
    if not isinstance(snapshot_results, list):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"La ejecución de matching {run.id} no contiene resultados válidos.",
        )

    scores: list[Decimal] = []
    counts: Counter[str] = Counter()
    try:
        for result in snapshot_results:
            if not isinstance(result, dict):
                raise ValueError("resultado inválido")
            eligibility = result["eligibility_status"]
            score = Decimal(str(result["compatibility_score"]))
            if eligibility not in {"eligible", "review_required", "ineligible"}:
                raise ValueError("estado de elegibilidad inválido")
            if not score.is_finite() or not ZERO <= score <= Decimal("100"):
                raise ValueError("puntaje fuera del rango")
            counts[eligibility] += 1
            if eligibility == "eligible":
                scores.append(score)
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"La ejecución de matching {run.id} contiene resultados inconsistentes.",
        ) from exc

    if (
        len(snapshot_results) != run.evaluated_students
        or counts["eligible"] != run.eligible_count
        or counts["review_required"] != run.review_required_count
        or counts["ineligible"] != run.ineligible_count
    ):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Los conteos de la ejecución de matching {run.id} no coinciden con su instantánea.",
        )
    return scores, counts


def get_call_analytics(db: Session, call_id: int) -> CallAnalyticsResponse:
    call = db.scalar(
        select(Call)
        .options(selectinload(Call.students), selectinload(Call.vacancies))
        .where(Call.id == call_id)
    )
    if call is None:
        raise _not_found()

    matching_runs = list(
        db.scalars(
            select(MatchingRun)
            .where(MatchingRun.call_id == call.id)
            .order_by(MatchingRun.created_at.desc(), MatchingRun.id.desc())
        )
    )
    latest_matching_by_vacancy: dict[int, MatchingRun] = {}
    for run in matching_runs:
        latest_matching_by_vacancy.setdefault(run.vacancy_id, run)

    eligible_scores_by_vacancy: dict[int, list[Decimal]] = {}
    for vacancy_id, run in latest_matching_by_vacancy.items():
        scores, _counts = _read_matching_scores(run)
        eligible_scores_by_vacancy[vacancy_id] = scores

    latest_optimization = db.scalar(
        select(OptimizationRun)
        .where(OptimizationRun.call_id == call.id)
        .order_by(OptimizationRun.created_at.desc(), OptimizationRun.id.desc())
        .limit(1)
    )
    assignment_rows: list[tuple[OptimizationAssignment, Student, Vacancy]] = []
    if latest_optimization is not None:
        assignment_rows = list(
            db.execute(
                select(OptimizationAssignment, Student, Vacancy)
                .join(Student, Student.id == OptimizationAssignment.student_id)
                .join(Vacancy, Vacancy.id == OptimizationAssignment.vacancy_id)
                .where(OptimizationAssignment.run_id == latest_optimization.id)
                .order_by(OptimizationAssignment.vacancy_id, OptimizationAssignment.student_id)
            )
        )
    assigned_by_vacancy: dict[int, int] = defaultdict(int)
    assignments: list[AnalyticsAssignment] = []
    for assignment, student, vacancy in assignment_rows:
        assigned_by_vacancy[vacancy.id] += 1
        try:
            matching_run_id = int(assignment.eligibility_snapshot["matching_run_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"La asignación {assignment.id} no tiene una ejecución de matching válida.",
            ) from exc
        student_name = " ".join(
            part for part in (student.first_name, student.last_name) if part
        ) or None
        assignments.append(
            AnalyticsAssignment(
                student_code=student.code,
                student_name=student_name,
                vacancy_id=vacancy.id,
                vacancy_title=vacancy.title,
                company_name=vacancy.company.commercial_name,
                compatibility_score=assignment.compatibility_score,
                matching_run_id=matching_run_id,
            )
        )

    evaluated_pairs = 0
    eligible_pairs = 0
    review_required_pairs = 0
    ineligible_pairs = 0
    eligible_scores: list[Decimal] = []
    buckets = {label: 0 for label, _lower, _upper in BUCKETS}
    for vacancy_id, run in latest_matching_by_vacancy.items():
        evaluated_pairs += run.evaluated_students
        eligible_pairs += run.eligible_count
        review_required_pairs += run.review_required_count
        ineligible_pairs += run.ineligible_count
        scores = eligible_scores_by_vacancy[vacancy_id]
        eligible_scores.extend(scores)
        for score in scores:
            score_point = int(score)
            for label, lower, upper in BUCKETS:
                if lower <= score_point <= upper:
                    buckets[label] += 1
                    break

    vacancies = sorted(call.vacancies, key=lambda item: (item.title.casefold(), item.id))
    vacancy_analytics = []
    for vacancy in vacancies:
        matching_run = latest_matching_by_vacancy.get(vacancy.id)
        vacancy_analytics.append(
            VacancyAnalytics(
                vacancy_id=vacancy.id,
                title=vacancy.title,
                company_name=vacancy.company.commercial_name,
                capacity=vacancy.capacity,
                matching_run_id=matching_run.id if matching_run else None,
                matching_computed_at=matching_run.created_at if matching_run else None,
                evaluated_pairs=matching_run.evaluated_students if matching_run else 0,
                eligible_pairs=matching_run.eligible_count if matching_run else 0,
                review_required_pairs=matching_run.review_required_count if matching_run else 0,
                ineligible_pairs=matching_run.ineligible_count if matching_run else 0,
                assigned_students=(
                    assigned_by_vacancy.get(vacancy.id, 0)
                    if latest_optimization is not None
                    else None
                ),
            )
        )

    current_total_capacity = sum(vacancy.capacity for vacancy in vacancies)
    optimization_analytics = None
    if latest_optimization is not None:
        assigned_count = len(assignments)
        optimization_analytics = OptimizationAnalytics(
            run_id=latest_optimization.id,
            method=latest_optimization.method,
            solver=latest_optimization.solver,
            status=latest_optimization.status,
            student_count=latest_optimization.student_count,
            eligible_pair_count=latest_optimization.eligible_pair_count,
            assigned_students=assigned_count,
            unassigned_students=max(0, latest_optimization.student_count - assigned_count),
            capacity_utilization_percent=(
                (Decimal(assigned_count) * Decimal("100") / Decimal(current_total_capacity))
                .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if current_total_capacity
                else None
            ),
            compatibility_score_sum=latest_optimization.compatibility_objective,
            runtime_seconds=latest_optimization.runtime_seconds,
            completed_at=latest_optimization.completed_at,
        )

    return CallAnalyticsResponse(
        call_id=call.id,
        call_name=call.name,
        academic_period=call.academic_period,
        call_status=call.status,
        participant_count=len(call.students),
        vacancy_count=len(vacancies),
        current_total_capacity=current_total_capacity,
        latest_matching_run_count=len(latest_matching_by_vacancy),
        evaluated_pairs=evaluated_pairs,
        eligible_pairs=eligible_pairs,
        review_required_pairs=review_required_pairs,
        ineligible_pairs=ineligible_pairs,
        eligible_rate_percent=(
            (Decimal(eligible_pairs) * Decimal("100") / Decimal(evaluated_pairs))
            .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if evaluated_pairs
            else None
        ),
        mean_eligible_compatibility=(
            (sum(eligible_scores, start=ZERO) / Decimal(len(eligible_scores)))
            .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if eligible_scores
            else None
        ),
        compatibility_buckets=[
            CompatibilityBucket(
                label=label,
                lower_bound=lower,
                upper_bound=upper,
                count=buckets[label],
            )
            for label, lower, upper in BUCKETS
        ],
        vacancies=vacancy_analytics,
        latest_optimization=optimization_analytics,
        assignments=assignments,
    )
