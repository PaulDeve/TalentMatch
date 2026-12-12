from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from time import perf_counter
from typing import Any

import pyomo.environ as pyo
from fastapi import HTTPException, status
from pyomo.common.errors import ApplicationError
from pyomo.opt import TerminationCondition
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.calls import Call
from app.models.enums import (
    AssignmentDecisionStatus,
    CallStatus,
    OptimizationMethod,
    OptimizationStatus,
    VacancyStatus,
)
from app.models.identity import User
from app.models.optimization import (
    AssignmentDecision,
    AuditLog,
    MatchingRun,
    Notification,
    OptimizationAssignment,
    OptimizationParameters,
    OptimizationRun,
    OptimizationScenarioComparison,
    OptimizationSensitivityAnalysis,
    ParetoFrontierAnalysis,
    RejectionIncident,
    ReoptimizationAuthorization,
)
from app.models.participation import Company, Vacancy
from app.services.assignment_decisions import load_decisions
from app.schemas.optimization import (
    OptimizationAssignmentResponse,
    OptimizationRequest,
    OptimizationRunResponse,
    OptimizationRunSummary,
    OptimizationScenarioComparisonRequest,
    OptimizationScenarioComparisonResponse,
    OptimizationScenarioComparisonSummary,
    OptimizationScenarioResultResponse,
    ParetoFrontierRequest,
    ParetoFrontierResponse,
    ParetoFrontierSummary,
    OptimizationSensitivityPointResponse,
    OptimizationSensitivityRequest,
    OptimizationSensitivityResponse,
    OptimizationSensitivitySummary,
    ReoptimizationAuthorizationRequest,
    ReoptimizationAuthorizationResponse,
)

SOLVER_NAME = "appsi_highs"
MAX_ELIGIBLE_PAIRS = 50_000
MAX_PARETO_COVERAGE_LEVELS = 500
ZERO = Decimal("0")


def _not_found(entity: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} no encontrado.")


def _available_vacancies(call: Call) -> list[Vacancy]:
    return sorted(
        [
            vacancy
            for vacancy in call.vacancies
            if vacancy.status == VacancyStatus.OPEN and vacancy.company.is_active
        ],
        key=lambda vacancy: (vacancy.title.casefold(), vacancy.id),
    )


def _build_pairs(
    db: Session,
    *,
    call: Call,
    vacancies: list[Vacancy],
    matching_run_ids: list[int],
) -> list[dict[str, Any]]:
    matching_runs = list(
        db.scalars(
            select(MatchingRun).where(MatchingRun.id.in_(matching_run_ids))
        )
    )
    if len(matching_runs) != len(matching_run_ids):
        raise _not_found("Ejecución de matching")

    runs_by_vacancy: dict[int, MatchingRun] = {}
    for run in matching_runs:
        if run.call_id != call.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Todas las ejecuciones de matching deben pertenecer a la convocatoria seleccionada.",
            )
        if run.vacancy_id in runs_by_vacancy:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Seleccione una sola ejecución de matching por vacante.",
            )
        runs_by_vacancy[run.vacancy_id] = run

    vacancy_ids = {vacancy.id for vacancy in vacancies}
    if set(runs_by_vacancy) != vacancy_ids:
        missing = sorted(vacancy_ids - set(runs_by_vacancy))
        extra = sorted(set(runs_by_vacancy) - vacancy_ids)
        details = []
        if missing:
            details.append(f"faltan ejecuciones para las vacantes {missing}")
        if extra:
            details.append(f"hay ejecuciones para vacantes que no están disponibles {extra}")
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Debe seleccionar exactamente una ejecución por vacante publicada: "
            + "; ".join(details)
            + ".",
        )

    call_student_ids = {student.id for student in call.students}
    pairs: list[dict[str, Any]] = []
    for vacancy in vacancies:
        matching_run = runs_by_vacancy[vacancy.id]
        if matching_run.algorithm != "deterministic_compatibility_v1":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"La ejecución {matching_run.id} usa un algoritmo de compatibilidad no soportado.",
            )
        results = matching_run.results_snapshot.get("results")
        if not isinstance(results, list):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"La ejecución {matching_run.id} no contiene resultados válidos.",
            )
        for result in results:
            if not isinstance(result, dict):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"La ejecución {matching_run.id} contiene un resultado inválido.",
                )
            try:
                student_id = int(result["student_id"])
                eligibility_status = result["eligibility_status"]
                compatibility_score = Decimal(str(result["compatibility_score"]))
                student_code = result["code"]
                student_name = result["name"]
            except (KeyError, TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"La ejecución {matching_run.id} contiene datos incompletos.",
                ) from exc
            if not isinstance(student_code, str) or not student_code.strip():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"La ejecución {matching_run.id} contiene un código de estudiante inválido.",
                )
            if not isinstance(student_name, str) or not student_name.strip():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"La ejecución {matching_run.id} contiene un nombre de estudiante inválido.",
                )
            if student_id not in call_student_ids:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"La ejecución {matching_run.id} incluye un estudiante ajeno a la convocatoria.",
                )
            if not ZERO <= compatibility_score <= Decimal("100"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"La ejecución {matching_run.id} contiene una puntuación fuera del rango permitido.",
                )
            if eligibility_status != "eligible":
                continue
            snapshot = dict(result)
            snapshot.update(
                {
                    "matching_run_id": matching_run.id,
                    "vacancy_id": vacancy.id,
                    "vacancy_title": vacancy.title,
                    "company_name": vacancy.company.commercial_name,
                    "capacity": vacancy.capacity,
                }
            )
            pairs.append(
                {
                    "student_id": student_id,
                    "vacancy_id": vacancy.id,
                    "score": compatibility_score,
                    "matching_run_id": matching_run.id,
                    "snapshot": snapshot,
                }
            )
    if len(pairs) > MAX_ELIGIBLE_PAIRS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"El modelo contiene {len(pairs)} pares elegibles; el límite síncrono es {MAX_ELIGIBLE_PAIRS}. Reduzca el tamaño de la convocatoria.",
        )
    return pairs


def _exclude_rejected_pairs(
    db: Session,
    *,
    call_id: int,
    pairs: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    rejected_pairs = set(
        db.execute(
            select(OptimizationAssignment.student_id, OptimizationAssignment.vacancy_id)
            .join(OptimizationRun, OptimizationRun.id == OptimizationAssignment.run_id)
            .join(
                AssignmentDecision,
                AssignmentDecision.assignment_id == OptimizationAssignment.id,
            )
            .where(
                OptimizationRun.call_id == call_id,
                AssignmentDecision.status == AssignmentDecisionStatus.REJECTED,
            )
        ).all()
    )
    remaining_pairs = [
        pair
        for pair in pairs
        if (pair["student_id"], pair["vacancy_id"]) not in rejected_pairs
    ]
    return remaining_pairs, len(pairs) - len(remaining_pairs)


def _prepare_analysis_inputs(
    db: Session,
    *,
    call_id: int,
    matching_run_ids: list[int],
) -> tuple[Call, list[Vacancy], list[dict[str, Any]]]:
    call = db.scalar(
        select(Call)
        .options(selectinload(Call.students), selectinload(Call.vacancies))
        .where(Call.id == call_id)
        .with_for_update()
    )
    if call is None:
        raise _not_found("Convocatoria")
    if call.status not in {
        CallStatus.OPEN,
        CallStatus.EVALUATION,
        CallStatus.PRELIMINARY_RESULTS,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La convocatoria debe estar abierta, en evaluación o con resultados preliminares para analizar.",
        )
    confirmed_assignment_id = db.scalar(
        select(AssignmentDecision.id)
        .join(
            OptimizationAssignment,
            OptimizationAssignment.id == AssignmentDecision.assignment_id,
        )
        .join(OptimizationRun, OptimizationRun.id == OptimizationAssignment.run_id)
        .where(
            OptimizationRun.call_id == call.id,
            AssignmentDecision.status == AssignmentDecisionStatus.INSTITUTIONALLY_CONFIRMED,
        )
        .limit(1)
    )
    if confirmed_assignment_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La convocatoria ya tiene una asignación confirmada; no se pueden analizar alternativas.",
        )
    vacancies = _available_vacancies(call)
    if not vacancies:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La convocatoria no contiene vacantes publicadas de empresas activas.",
        )
    pairs = _build_pairs(
        db,
        call=call,
        vacancies=vacancies,
        matching_run_ids=matching_run_ids,
    )
    pairs, _ = _exclude_rejected_pairs(db, call_id=call.id, pairs=pairs)
    return call, vacancies, pairs


def _extract_solution(model: pyo.ConcreteModel) -> list[int]:
    assignments = []
    for index in model.x:
        value = model.x[index].value
        if value is not None and value >= 0.5:
            assignments.append(int(index))
    return assignments


def _build_assignment_model(
    pairs: list[dict[str, Any]],
    *,
    vacancy_capacities: dict[int, int],
) -> tuple[pyo.ConcreteModel, Any, Any]:
    model = pyo.ConcreteModel()
    model.pair_indices = pyo.Set(initialize=range(len(pairs)))
    model.x = pyo.Var(model.pair_indices, domain=pyo.Binary)
    model.limits = pyo.ConstraintList()
    by_student: dict[int, list[int]] = defaultdict(list)
    by_vacancy: dict[int, list[int]] = defaultdict(list)
    for index, pair in enumerate(pairs):
        by_student[pair["student_id"]].append(index)
        by_vacancy[pair["vacancy_id"]].append(index)
    for variables in by_student.values():
        model.limits.add(sum(model.x[index] for index in variables) <= 1)
    for vacancy_id, variables in by_vacancy.items():
        model.limits.add(
            sum(model.x[index] for index in variables) <= vacancy_capacities[vacancy_id]
        )
    assignment_count = sum(model.x[index] for index in model.pair_indices)
    compatibility_score = sum(
        float(pair["score"]) * model.x[index]
        for index, pair in enumerate(pairs)
    )
    return model, assignment_count, compatibility_score


def _build_weighted_assignment_model(
    pairs: list[dict[str, Any]],
    *,
    vacancy_capacities: dict[int, int],
    assignment_upper_bound: int,
) -> pyo.ConcreteModel:
    model, assignment_count, compatibility_score = _build_assignment_model(
        pairs,
        vacancy_capacities=vacancy_capacities,
    )
    model.coverage_weight = pyo.Param(initialize=0, mutable=True)
    model.compatibility_weight = pyo.Param(initialize=1, mutable=True)
    model.objective = pyo.Objective(
        expr=(
            model.coverage_weight * assignment_count / assignment_upper_bound
            + model.compatibility_weight
            * compatibility_score
            / (100 * assignment_upper_bound)
        ),
        sense=pyo.maximize,
    )
    return model


def _solve_once(solver, model: pyo.ConcreteModel, time_limit: float):
    solver.options["time_limit"] = max(0.1, time_limit)
    return solver.solve(model, tee=False, load_solutions=True)


def _result_status(results, has_solution: bool) -> OptimizationStatus:
    termination = results.solver.termination_condition
    if termination == TerminationCondition.optimal:
        return OptimizationStatus.OPTIMAL
    if termination == TerminationCondition.infeasible:
        return OptimizationStatus.INFEASIBLE
    if termination == TerminationCondition.maxTimeLimit:
        return OptimizationStatus.TIME_LIMIT
    if has_solution:
        return OptimizationStatus.FEASIBLE
    return OptimizationStatus.SOLVER_ERROR


def _solve_model(
    pairs: list[dict[str, Any]],
    *,
    student_ids: list[int],
    vacancy_capacities: dict[int, int],
    request: OptimizationRequest,
) -> tuple[OptimizationStatus, list[int], str]:
    model, assignment_count, compatibility_score = _build_assignment_model(
        pairs,
        vacancy_capacities=vacancy_capacities,
    )
    if request.method == OptimizationMethod.LEXICOGRAPHIC:
        model.objective = pyo.Objective(expr=assignment_count, sense=pyo.maximize)
    else:
        assignment_upper_bound = max(1, min(len(student_ids), sum(vacancy_capacities.values())))
        coverage_fraction = assignment_count / assignment_upper_bound
        mean_score_fraction = compatibility_score / (100 * assignment_upper_bound)
        weighted_objective = (
            float(request.coverage_weight) * coverage_fraction
            + float(request.compatibility_weight) * mean_score_fraction
        )
        model.objective = pyo.Objective(expr=weighted_objective, sense=pyo.maximize)

    solver = pyo.SolverFactory(SOLVER_NAME)
    if solver is None or not solver.available(exception_flag=False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"El solver {SOLVER_NAME} no está instalado o disponible.",
        )

    start = perf_counter()
    try:
        first_result = _solve_once(solver, model, request.time_limit_seconds)
    except ApplicationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"HiGHS no pudo resolver el modelo: {exc}",
        ) from exc
    first_solution = _extract_solution(model)
    outcome = _result_status(first_result, bool(first_solution))
    message = str(first_result.solver.termination_condition)
    if request.method != OptimizationMethod.LEXICOGRAPHIC or outcome != OptimizationStatus.OPTIMAL:
        return outcome, first_solution, message

    maximum_coverage = len(first_solution)
    model.limits.add(assignment_count == maximum_coverage)
    model.del_component(model.objective)
    model.objective = pyo.Objective(expr=compatibility_score, sense=pyo.maximize)
    remaining = request.time_limit_seconds - (perf_counter() - start)
    if remaining <= 0:
        return OptimizationStatus.TIME_LIMIT, first_solution, "Tiempo agotado después de optimizar cobertura."
    try:
        second_result = _solve_once(solver, model, remaining)
    except ApplicationError as exc:
        return (
            OptimizationStatus.FEASIBLE,
            first_solution,
            f"Cobertura óptima; no se pudo completar la segunda fase de compatibilidad: {exc}",
        )
    second_solution = _extract_solution(model)
    second_status = _result_status(second_result, bool(second_solution))
    if second_solution and second_status in {
        OptimizationStatus.OPTIMAL,
        OptimizationStatus.FEASIBLE,
        OptimizationStatus.TIME_LIMIT,
    }:
        return (
            second_status,
            second_solution,
            f"Fase de cobertura óptima; compatibilidad: {second_result.solver.termination_condition}",
        )
    return (
        OptimizationStatus.FEASIBLE,
        first_solution,
        f"Cobertura óptima; se conserva esa solución porque la segunda fase terminó con {second_result.solver.termination_condition}.",
    )


def _load_run(db: Session, run_id: int) -> OptimizationRunResponse:
    run = db.get(OptimizationRun, run_id)
    if run is None:
        raise _not_found("Ejecución de optimización")
    parameters = db.scalar(
        select(OptimizationParameters).where(OptimizationParameters.run_id == run.id)
    )
    if parameters is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"La ejecución {run.id} no tiene parámetros persistidos.",
        )
    rows = list(
        db.scalars(
            select(OptimizationAssignment)
            .where(OptimizationAssignment.run_id == run.id)
            .order_by(OptimizationAssignment.vacancy_id, OptimizationAssignment.student_id)
        )
    )
    events_by_assignment, stages_by_assignment = load_decisions(
        db, [item.id for item in rows]
    )
    assignments = []
    for item in rows:
        snapshot = item.eligibility_snapshot
        assignments.append(
            OptimizationAssignmentResponse(
                assignment_id=item.id,
                student_id=item.student_id,
                vacancy_id=item.vacancy_id,
                student_code=snapshot["code"],
                student_name=snapshot["name"],
                vacancy_title=snapshot["vacancy_title"],
                company_name=snapshot["company_name"],
                compatibility_score=item.compatibility_score,
                matching_run_id=snapshot["matching_run_id"],
                explanation=item.explanation or "",
                eligibility_snapshot=snapshot,
                decision_stage=stages_by_assignment[item.id],
                decisions=events_by_assignment[item.id],
                general_state=item.general_state,
                student_state=item.student_state,
                company_state=item.company_state,
                university_state=item.university_state,
                response_deadline=item.response_deadline,
            )
        )
    return OptimizationRunResponse(
        run_id=run.id,
        call_id=run.call_id,
        method=run.method,
        solver=run.solver,
        status=run.status,
        student_count=run.student_count,
        vacancy_count=run.vacancy_count,
        eligible_pair_count=run.eligible_pair_count,
        coverage_objective=run.coverage_objective,
        compatibility_objective=run.compatibility_objective,
        runtime_seconds=run.runtime_seconds,
        solver_message=run.solver_message,
        parameters=parameters.parameters,
        result_summary=run.result_summary,
        started_at=run.started_at,
        completed_at=run.completed_at,
        assignments=assignments,
    )


def authorize_reoptimization(
    db: Session,
    call_id: int,
    request: ReoptimizationAuthorizationRequest,
    *,
    actor: User,
) -> ReoptimizationAuthorizationResponse:
    call = db.scalar(
        select(Call)
        .options(selectinload(Call.students), selectinload(Call.vacancies))
        .where(Call.id == call_id)
        .with_for_update()
    )
    if call is None:
        raise _not_found("Convocatoria")
    original_run = db.get(OptimizationRun, request.original_run_id)
    if original_run is None or original_run.call_id != call.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La ejecución original no pertenece a esta convocatoria.",
        )
    incident = None
    if request.incident_id is not None:
        incident = db.get(RejectionIncident, request.incident_id)
        if incident is None or incident.call_id != call.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Incidencia de rechazo no encontrada.",
            )
    if len(request.justification.strip()) < 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La justificación debe tener al menos 20 caracteres.",
        )

    snapshot = {
        "call_id": call.id,
        "original_run_id": original_run.id,
        "incident_id": request.incident_id,
        "participant_students": len(call.students),
        "participant_vacancies": len(call.vacancies),
        "matching_run_ids": request.matching_run_ids,
        "method": request.method.value,
        "coverage_weight": str(request.coverage_weight),
        "compatibility_weight": str(request.compatibility_weight),
        "time_limit_seconds": request.time_limit_seconds,
    }
    authorization = ReoptimizationAuthorization(
        call_id=call.id,
        incident_id=request.incident_id,
        original_run_id=original_run.id,
        authorized_by_user_id=actor.id,
        justification=request.justification.strip(),
        status="AUTORIZADA" if request.authorized else "DENEGADA",
        snapshot=snapshot,
        resolved_at=datetime.now(timezone.utc),
    )
    db.add(authorization)
    db.flush()

    if incident is not None:
        incident.status = (
            "REOPTIMIZACION_AUTORIZADA"
            if request.authorized
            else "REOPTIMIZACION_DENEGADA"
        )
        incident.reviewed_by_user_id = actor.id
        incident.reviewed_at = datetime.now(timezone.utc)
        incident.resolution = request.justification.strip()

    if not request.authorized:
        db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="reoptimization.denied",
                entity_type="reoptimization_authorization",
                entity_id=str(authorization.id),
                details={"call_id": call.id, "original_run_id": original_run.id},
            )
        )
        db.commit()
        db.refresh(authorization)
        return ReoptimizationAuthorizationResponse(
            authorization_id=authorization.id,
            call_id=authorization.call_id,
            incident_id=authorization.incident_id,
            original_run_id=authorization.original_run_id,
            new_run_id=None,
            status=authorization.status,
            justification=authorization.justification,
            snapshot=authorization.snapshot,
            resolved_at=authorization.resolved_at,
            created_at=authorization.created_at,
        )

    optimization_request = OptimizationRequest(
        matching_run_ids=request.matching_run_ids,
        method=request.method,
        coverage_weight=request.coverage_weight,
        compatibility_weight=request.compatibility_weight,
        time_limit_seconds=request.time_limit_seconds,
        reoptimization_authorization_id=authorization.id,
    )
    db.commit()
    new_run = create_optimization(
        db,
        call.id,
        optimization_request,
        actor=actor,
    )
    authorization = db.get(ReoptimizationAuthorization, authorization.id)
    if authorization is None:
        raise _not_found("Autorización de reoptimización")
    return ReoptimizationAuthorizationResponse(
        authorization_id=authorization.id,
        call_id=authorization.call_id,
        incident_id=authorization.incident_id,
        original_run_id=authorization.original_run_id,
        new_run_id=new_run.run_id,
        status=authorization.status,
        justification=authorization.justification,
        snapshot=authorization.snapshot,
        resolved_at=authorization.resolved_at,
        created_at=authorization.created_at,
    )


def create_optimization(
    db: Session,
    call_id: int,
    request: OptimizationRequest,
    *,
    actor: User,
) -> OptimizationRunResponse:
    call = db.scalar(
        select(Call)
        .options(selectinload(Call.students), selectinload(Call.vacancies))
        .where(Call.id == call_id)
        .with_for_update()
    )
    if call is None:
        raise _not_found("Convocatoria")
    reoptimization_authorization = None
    if request.reoptimization_authorization_id is not None:
        reoptimization_authorization = db.get(
            ReoptimizationAuthorization,
            request.reoptimization_authorization_id,
        )
        if (
            reoptimization_authorization is None
            or reoptimization_authorization.call_id != call.id
            or reoptimization_authorization.status != "AUTORIZADA"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="La reoptimización debe estar autorizada expresamente para esta convocatoria.",
            )
    if call.status not in {
        CallStatus.OPEN,
        CallStatus.EVALUATION,
        CallStatus.PRELIMINARY_RESULTS,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La convocatoria debe estar abierta, en evaluación o con resultados preliminares para optimizar.",
        )
    confirmed_assignment_id = db.scalar(
        select(AssignmentDecision.id)
        .join(
            OptimizationAssignment,
            OptimizationAssignment.id == AssignmentDecision.assignment_id,
        )
        .join(OptimizationRun, OptimizationRun.id == OptimizationAssignment.run_id)
        .where(
            OptimizationRun.call_id == call.id,
            AssignmentDecision.status == AssignmentDecisionStatus.INSTITUTIONALLY_CONFIRMED,
        )
        .limit(1)
    )
    if confirmed_assignment_id is not None and reoptimization_authorization is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La convocatoria ya tiene una asignación confirmada; no se puede iniciar una optimización que la sustituya.",
        )

    vacancies = _available_vacancies(call)
    if not vacancies:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="La convocatoria no contiene vacantes publicadas de empresas activas.",
        )
    started_at = datetime.now(timezone.utc)
    runtime_started = perf_counter()
    pairs = _build_pairs(
        db,
        call=call,
        vacancies=vacancies,
        matching_run_ids=request.matching_run_ids,
    )
    pairs, rejected_pairs_excluded = _exclude_rejected_pairs(
        db,
        call_id=call.id,
        pairs=pairs,
    )

    vacancy_capacities = {vacancy.id: vacancy.capacity for vacancy in vacancies}
    confirmed_by_vacancy: dict[int, int] = defaultdict(int)
    confirmed_student_ids: set[int] = set()
    confirmed_assignments = db.scalars(
        select(OptimizationAssignment)
        .join(OptimizationRun, OptimizationRun.id == OptimizationAssignment.run_id)
        .join(
            AssignmentDecision,
            AssignmentDecision.assignment_id == OptimizationAssignment.id,
        )
        .where(
            OptimizationRun.call_id == call.id,
            AssignmentDecision.status == AssignmentDecisionStatus.INSTITUTIONALLY_CONFIRMED,
        )
    )
    for assignment in confirmed_assignments:
        confirmed_by_vacancy[assignment.vacancy_id] += 1
        confirmed_student_ids.add(assignment.student_id)
    if reoptimization_authorization is not None:
        pairs = [
            pair for pair in pairs
            if pair["student_id"] not in confirmed_student_ids
        ]
    for vacancy_id, confirmed_count in confirmed_by_vacancy.items():
        vacancy_capacities[vacancy_id] = max(
            0,
            vacancy_capacities[vacancy_id] - confirmed_count,
        )
    if pairs:
        solver_status, selected_indices, solver_message = _solve_model(
            pairs,
            student_ids=[student.id for student in call.students],
            vacancy_capacities=vacancy_capacities,
            request=request,
        )
    else:
        solver_status = OptimizationStatus.OPTIMAL
        selected_indices = []
        solver_message = "No existen pares elegibles; la solución óptima no asigna estudiantes."

    compatibility_total = sum(
        (pairs[index]["score"] for index in selected_indices),
        start=ZERO,
    )
    assignments_by_vacancy: dict[int, int] = defaultdict(int)
    for index in selected_indices:
        assignments_by_vacancy[pairs[index]["vacancy_id"]] += 1

    parameters = {
        "matching_run_ids": sorted(request.matching_run_ids),
        "method": request.method.value,
        "coverage_weight": str(request.coverage_weight),
        "compatibility_weight": str(request.compatibility_weight),
        "time_limit_seconds": request.time_limit_seconds,
        "eligible_pair_limit": MAX_ELIGIBLE_PAIRS,
        "rejected_pairs_excluded": rejected_pairs_excluded,
        "objective_definition": (
            "Maximizar cantidad asignada y, manteniendo esa cobertura óptima, "
            "maximizar suma de compatibilidad."
            if request.method == OptimizationMethod.LEXICOGRAPHIC
            else "Maximizar suma ponderada normalizada de cobertura y compatibilidad."
        ),
    }
    summary = {
        "assigned_students": len(selected_indices),
        "unassigned_students": len(call.students) - len(selected_indices),
        "compatibility_score_sum": str(compatibility_total),
        "assignments_by_vacancy": {
            str(vacancy_id): count for vacancy_id, count in sorted(assignments_by_vacancy.items())
        },
        "matching_run_ids": sorted(request.matching_run_ids),
        "rejected_pairs_excluded": rejected_pairs_excluded,
    }
    elapsed = Decimal(str(perf_counter() - runtime_started)).quantize(Decimal("0.0001"))
    completed_at = datetime.now(timezone.utc)
    run = OptimizationRun(
        call_id=call.id,
        requested_by_user_id=actor.id,
        method=request.method,
        solver=SOLVER_NAME,
        status=solver_status,
        student_count=len(call.students),
        vacancy_count=len(vacancies),
        eligible_pair_count=len(pairs),
        compatibility_objective=compatibility_total,
        coverage_objective=len(selected_indices),
        runtime_seconds=elapsed,
        solver_message=solver_message,
        result_summary=summary,
        started_at=started_at,
        completed_at=completed_at,
    )
    db.add(run)
    try:
        db.flush()
        db.add(
            OptimizationParameters(
                run_id=run.id,
                parameters=parameters,
            )
        )
        assignments = [
            OptimizationAssignment(
                run_id=run.id,
                student_id=pairs[index]["student_id"],
                vacancy_id=pairs[index]["vacancy_id"],
                compatibility_score=pairs[index]["score"],
                eligibility_snapshot=pairs[index]["snapshot"],
                general_state="PENDIENTE_ESTUDIANTE",
                student_state="PENDIENTE",
                company_state="NO_HABILITADA",
                university_state="PENDIENTE",
                response_deadline=datetime.now(timezone.utc) + timedelta(days=7),
                explanation=(
                    f"Elegible según la ejecución de matching "
                    f"{pairs[index]['matching_run_id']}; compatibilidad "
                    f"{pairs[index]['score']} %."
                ),
            )
            for index in selected_indices
        ]
        db.add_all(assignments)
        student_by_id = {student.id: student for student in call.students}
        vacancy_by_id = {vacancy.id: vacancy for vacancy in vacancies}
        db.flush()
        for assignment in assignments:
            student = student_by_id.get(assignment.student_id)
            vacancy = vacancy_by_id.get(assignment.vacancy_id)
            if student is not None and student.user_id is not None and vacancy is not None:
                db.add(
                    Notification(
                        user_id=student.user_id,
                        title="Nueva propuesta de asignación",
                        message=f"Tiene una propuesta para {vacancy.title}. Debe responder antes de la fecha límite.",
                    )
                )
        if solver_status in {OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE} or (
            solver_status == OptimizationStatus.TIME_LIMIT and selected_indices
        ):
            call.status = CallStatus.PRELIMINARY_RESULTS
        db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="optimization.completed",
                entity_type="optimization_run",
                entity_id=str(run.id),
                details={
                    "call_id": call.id,
                    "method": request.method.value,
                    "status": solver_status.value,
                    "assignment_count": len(selected_indices),
                },
            )
        )
        if reoptimization_authorization is not None:
            reoptimization_authorization.new_run_id = run.id
            reoptimization_authorization.resolved_at = completed_at
            reoptimization_authorization.status = "AUTORIZADA"
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar la ejecución y sus asignaciones.",
        ) from exc
    return _load_run(db, run.id)


def list_optimization_runs(
    db: Session,
    call_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[OptimizationRunSummary], int]:
    if db.get(Call, call_id) is None:
        raise _not_found("Convocatoria")
    statement = (
        select(OptimizationRun)
        .where(OptimizationRun.call_id == call_id)
        .order_by(OptimizationRun.created_at.desc(), OptimizationRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = list(db.scalars(statement))
    total = db.scalar(
        select(func.count(OptimizationRun.id)).where(OptimizationRun.call_id == call_id)
    ) or 0
    return [
        OptimizationRunSummary(
            run_id=run.id,
            call_id=run.call_id,
            method=run.method,
            solver=run.solver,
            status=run.status,
            student_count=run.student_count,
            vacancy_count=run.vacancy_count,
            eligible_pair_count=run.eligible_pair_count,
            coverage_objective=run.coverage_objective,
            compatibility_objective=run.compatibility_objective,
            runtime_seconds=run.runtime_seconds,
            created_at=run.created_at,
        )
        for run in rows
    ], total


def get_optimization_run(db: Session, run_id: int) -> OptimizationRunResponse:
    return _load_run(db, run_id)


def _pareto_frontier_response(
    analysis: ParetoFrontierAnalysis,
) -> ParetoFrontierResponse:
    return ParetoFrontierResponse(
        analysis_id=analysis.id,
        call_id=analysis.call_id,
        solver=analysis.solver,
        status=analysis.status,
        eligible_pair_count=analysis.eligible_pair_count,
        coverage_limit=analysis.coverage_limit,
        max_coverage=analysis.max_coverage,
        evaluated_coverage_levels=analysis.evaluated_coverage_levels,
        time_limit_seconds=analysis.time_limit_seconds,
        runtime_seconds=analysis.runtime_seconds,
        matching_run_ids=analysis.matching_run_ids,
        solver_message=analysis.solver_message,
        frontier=[
            {
                "coverage": point["coverage"],
                "compatibility_score_sum": point["compatibility_score_sum"],
            }
            for point in analysis.frontier_snapshot
        ],
        created_at=analysis.created_at,
    )


def _sensitivity_response(
    analysis: OptimizationSensitivityAnalysis,
) -> OptimizationSensitivityResponse:
    return OptimizationSensitivityResponse(
        analysis_id=analysis.id,
        call_id=analysis.call_id,
        solver=analysis.solver,
        status=analysis.status,
        eligible_pair_count=analysis.eligible_pair_count,
        requested_points=analysis.requested_points,
        completed_points=analysis.completed_points,
        time_limit_seconds=analysis.time_limit_seconds,
        runtime_seconds=analysis.runtime_seconds,
        matching_run_ids=analysis.matching_run_ids,
        solver_message=analysis.solver_message,
        samples=[
            OptimizationSensitivityPointResponse(**sample)
            for sample in analysis.results_snapshot
        ],
        created_at=analysis.created_at,
    )


def create_sensitivity_analysis(
    db: Session,
    call_id: int,
    request: OptimizationSensitivityRequest,
    *,
    actor: User,
) -> OptimizationSensitivityResponse:
    call, vacancies, pairs = _prepare_analysis_inputs(
        db,
        call_id=call_id,
        matching_run_ids=request.matching_run_ids,
    )
    vacancy_capacities = {vacancy.id: vacancy.capacity for vacancy in vacancies}
    assignment_upper_bound = max(
        1,
        min(len(call.students), sum(vacancy_capacities.values())),
    )
    step = Decimal("1") / Decimal(request.points - 1)
    weights = [
        (
            (step * index).quantize(Decimal("0.0001")),
            Decimal("1") - (step * index).quantize(Decimal("0.0001")),
        )
        for index in range(request.points)
    ]
    started = perf_counter()
    samples: list[dict[str, Any]] = []
    messages: list[str] = []
    previous_assignments: set[tuple[int, int]] | None = None

    if not pairs:
        for coverage_weight, compatibility_weight in weights:
            samples.append(
                {
                    "coverage_weight": str(coverage_weight),
                    "compatibility_weight": str(compatibility_weight),
                    "status": OptimizationStatus.OPTIMAL.value,
                    "coverage": 0,
                    "compatibility_score_sum": "0",
                    "normalized_objective": "0",
                    "changed_assignments": 0 if previous_assignments is not None else None,
                }
            )
            previous_assignments = set()
        messages.append("No hay pares elegibles; todos los pesos producen la asignación vacía.")
    else:
        model = _build_weighted_assignment_model(
            pairs,
            vacancy_capacities=vacancy_capacities,
            assignment_upper_bound=assignment_upper_bound,
        )
        solver = pyo.SolverFactory(SOLVER_NAME)
        if solver is None or not solver.available(exception_flag=False):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"El solver {SOLVER_NAME} no está instalado o disponible.",
            )

        for index, (coverage_weight, compatibility_weight) in enumerate(weights):
            remaining = request.time_limit_seconds - (perf_counter() - started)
            if remaining <= 0:
                messages.append(
                    f"Presupuesto agotado antes del punto de peso {coverage_weight}."
                )
                break
            points_remaining = len(weights) - index
            model.coverage_weight.set_value(float(coverage_weight))
            model.compatibility_weight.set_value(float(compatibility_weight))
            try:
                result = _solve_once(solver, model, remaining / points_remaining)
            except ApplicationError as exc:
                samples.append(
                    {
                        "coverage_weight": str(coverage_weight),
                        "compatibility_weight": str(compatibility_weight),
                        "status": OptimizationStatus.SOLVER_ERROR.value,
                        "coverage": None,
                        "compatibility_score_sum": None,
                        "normalized_objective": None,
                        "changed_assignments": None,
                    }
                )
                messages.append(
                    f"HiGHS falló para el peso de cobertura {coverage_weight}: {exc}"
                )
                previous_assignments = None
                break

            indices = _extract_solution(model)
            outcome = _result_status(result, bool(indices))
            has_solution = outcome in {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE,
            } or (outcome == OptimizationStatus.TIME_LIMIT and bool(indices))
            if has_solution:
                assignment_set = {
                    (pairs[item]["student_id"], pairs[item]["vacancy_id"])
                    for item in indices
                }
                score = sum(
                    (pairs[item]["score"] for item in indices),
                    start=ZERO,
                )
                normalized = (
                    coverage_weight * Decimal(len(indices)) / assignment_upper_bound
                    + compatibility_weight
                    * score
                    / (Decimal("100") * assignment_upper_bound)
                ).quantize(Decimal("0.000001"))
                changed_assignments = (
                    len(previous_assignments.symmetric_difference(assignment_set))
                    if outcome == OptimizationStatus.OPTIMAL
                    and previous_assignments is not None
                    else None
                )
                samples.append(
                    {
                        "coverage_weight": str(coverage_weight),
                        "compatibility_weight": str(compatibility_weight),
                        "status": outcome.value,
                        "coverage": len(indices),
                        "compatibility_score_sum": str(score),
                        "normalized_objective": str(normalized),
                        "changed_assignments": changed_assignments,
                    }
                )
                previous_assignments = (
                    assignment_set if outcome == OptimizationStatus.OPTIMAL else None
                )
            else:
                samples.append(
                    {
                        "coverage_weight": str(coverage_weight),
                        "compatibility_weight": str(compatibility_weight),
                        "status": outcome.value,
                        "coverage": None,
                        "compatibility_score_sum": None,
                        "normalized_objective": None,
                        "changed_assignments": None,
                    }
                )
                previous_assignments = None

            if outcome != OptimizationStatus.OPTIMAL:
                messages.append(
                    f"Peso de cobertura {coverage_weight}: estado {outcome.value}; "
                    "el resultado no está certificado como óptimo."
                )

    complete = len(samples) == len(weights) and all(
        sample["status"] == OptimizationStatus.OPTIMAL.value
        for sample in samples
    )
    runtime = Decimal(str(perf_counter() - started)).quantize(Decimal("0.0001"))
    solver_message = (
        "Todos los puntos muestreados alcanzaron optimalidad."
        if complete
        else "Análisis incompleto. " + " ".join(messages)
    )
    analysis = OptimizationSensitivityAnalysis(
        call_id=call.id,
        requested_by_user_id=actor.id,
        solver=SOLVER_NAME,
        status="complete" if complete else "incomplete",
        eligible_pair_count=len(pairs),
        time_limit_seconds=request.time_limit_seconds,
        requested_points=len(weights),
        completed_points=len(samples),
        runtime_seconds=runtime,
        matching_run_ids=sorted(request.matching_run_ids),
        results_snapshot=samples,
        solver_message=solver_message,
    )
    db.add(analysis)
    try:
        db.flush()
        db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="optimization.sensitivity_analysis.created",
                entity_type="optimization_sensitivity_analysis",
                entity_id=str(analysis.id),
                details={
                    "call_id": call.id,
                    "status": analysis.status,
                    "sample_count": len(samples),
                    "eligible_pair_count": len(pairs),
                },
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar el análisis de sensibilidad.",
        ) from exc
    db.refresh(analysis)
    return _sensitivity_response(analysis)


def list_sensitivity_analyses(
    db: Session,
    call_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[OptimizationSensitivitySummary], int]:
    if db.get(Call, call_id) is None:
        raise _not_found("Convocatoria")
    statement = (
        select(OptimizationSensitivityAnalysis)
        .where(OptimizationSensitivityAnalysis.call_id == call_id)
        .order_by(
            OptimizationSensitivityAnalysis.created_at.desc(),
            OptimizationSensitivityAnalysis.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    rows = list(db.scalars(statement))
    total = db.scalar(
        select(func.count(OptimizationSensitivityAnalysis.id)).where(
            OptimizationSensitivityAnalysis.call_id == call_id
        )
    ) or 0
    return [
        OptimizationSensitivitySummary(
            analysis_id=analysis.id,
            call_id=analysis.call_id,
            solver=analysis.solver,
            status=analysis.status,
            eligible_pair_count=analysis.eligible_pair_count,
            requested_points=analysis.requested_points,
            completed_points=analysis.completed_points,
            runtime_seconds=analysis.runtime_seconds,
            created_at=analysis.created_at,
        )
        for analysis in rows
    ], total


def get_sensitivity_analysis(
    db: Session,
    analysis_id: int,
) -> OptimizationSensitivityResponse:
    analysis = db.get(OptimizationSensitivityAnalysis, analysis_id)
    if analysis is None:
        raise _not_found("Análisis de sensibilidad")
    return _sensitivity_response(analysis)


def _scenario_comparison_response(
    comparison: OptimizationScenarioComparison,
) -> OptimizationScenarioComparisonResponse:
    return OptimizationScenarioComparisonResponse(
        comparison_id=comparison.id,
        call_id=comparison.call_id,
        solver=comparison.solver,
        status=comparison.status,
        eligible_pair_count=comparison.eligible_pair_count,
        requested_scenarios=comparison.requested_scenarios,
        completed_scenarios=comparison.completed_scenarios,
        time_limit_seconds=comparison.time_limit_seconds,
        runtime_seconds=comparison.runtime_seconds,
        matching_run_ids=comparison.matching_run_ids,
        solver_message=comparison.solver_message,
        scenarios=[
            OptimizationScenarioResultResponse.model_validate(result)
            for result in comparison.results_snapshot
        ],
        created_at=comparison.created_at,
    )


def create_scenario_comparison(
    db: Session,
    call_id: int,
    request: OptimizationScenarioComparisonRequest,
    *,
    actor: User,
) -> OptimizationScenarioComparisonResponse:
    call, vacancies, pairs = _prepare_analysis_inputs(
        db,
        call_id=call_id,
        matching_run_ids=request.matching_run_ids,
    )
    vacancy_capacities = {vacancy.id: vacancy.capacity for vacancy in vacancies}
    assignment_upper_bound = max(
        1,
        min(len(call.students), sum(vacancy_capacities.values())),
    )
    started = perf_counter()
    results: list[dict[str, Any]] = []
    messages: list[str] = []
    previous_assignments: set[tuple[int, int]] | None = None
    completed_scenarios = 0

    if not pairs:
        for scenario in request.scenarios:
            results.append(
                {
                    "name": scenario.name.strip(),
                    "coverage_weight": str(scenario.coverage_weight),
                    "compatibility_weight": str(scenario.compatibility_weight),
                    "status": OptimizationStatus.OPTIMAL.value,
                    "coverage": 0,
                    "compatibility_score_sum": "0",
                    "normalized_objective": "0",
                    "changed_assignments": (
                        0 if previous_assignments is not None else None
                    ),
                    "assignments": [],
                }
            )
            previous_assignments = set()
            completed_scenarios += 1
        messages.append(
            "No hay pares elegibles; todos los escenarios producen la asignación vacía."
        )
    else:
        model = _build_weighted_assignment_model(
            pairs,
            vacancy_capacities=vacancy_capacities,
            assignment_upper_bound=assignment_upper_bound,
        )
        solver = pyo.SolverFactory(SOLVER_NAME)
        if solver is None or not solver.available(exception_flag=False):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"El solver {SOLVER_NAME} no está instalado o disponible.",
            )

        for index, scenario in enumerate(request.scenarios):
            remaining = request.time_limit_seconds - (perf_counter() - started)
            if remaining <= 0:
                messages.append(
                    f"Presupuesto agotado antes del escenario {scenario.name.strip()}."
                )
                break
            scenarios_left = len(request.scenarios) - index
            model.coverage_weight.set_value(float(scenario.coverage_weight))
            model.compatibility_weight.set_value(float(scenario.compatibility_weight))
            try:
                result = _solve_once(solver, model, remaining / scenarios_left)
            except ApplicationError as exc:
                results.append(
                    {
                        "name": scenario.name.strip(),
                        "coverage_weight": str(scenario.coverage_weight),
                        "compatibility_weight": str(scenario.compatibility_weight),
                        "status": OptimizationStatus.SOLVER_ERROR.value,
                        "coverage": None,
                        "compatibility_score_sum": None,
                        "normalized_objective": None,
                        "changed_assignments": None,
                        "assignments": [],
                    }
                )
                completed_scenarios += 1
                messages.append(f"HiGHS falló para {scenario.name.strip()}: {exc}")
                previous_assignments = None
                break

            completed_scenarios += 1
            indices = _extract_solution(model)
            outcome = _result_status(result, bool(indices))
            has_solution = outcome in {
                OptimizationStatus.OPTIMAL,
                OptimizationStatus.FEASIBLE,
            } or (outcome == OptimizationStatus.TIME_LIMIT and bool(indices))
            if has_solution:
                assignment_set = {
                    (pairs[item]["student_id"], pairs[item]["vacancy_id"])
                    for item in indices
                }
                score = sum(
                    (pairs[item]["score"] for item in indices),
                    start=ZERO,
                )
                normalized = (
                    scenario.coverage_weight * Decimal(len(indices))
                    / assignment_upper_bound
                    + scenario.compatibility_weight * score
                    / (Decimal("100") * assignment_upper_bound)
                ).quantize(Decimal("0.000001"))
                changed_assignments = (
                    len(previous_assignments.symmetric_difference(assignment_set))
                    if outcome == OptimizationStatus.OPTIMAL
                    and previous_assignments is not None
                    else None
                )
                pair_by_assignment = {
                    (pairs[item]["student_id"], pairs[item]["vacancy_id"]): pairs[item]
                    for item in indices
                }
                assignment_pairs = [
                    {
                        "student_id": student_id,
                        "vacancy_id": vacancy_id,
                        "student_code": pair_by_assignment[
                            (student_id, vacancy_id)
                        ]["snapshot"]["code"],
                        "student_name": pair_by_assignment[
                            (student_id, vacancy_id)
                        ]["snapshot"]["name"],
                        "vacancy_title": pair_by_assignment[
                            (student_id, vacancy_id)
                        ]["snapshot"]["vacancy_title"],
                        "company_name": pair_by_assignment[
                            (student_id, vacancy_id)
                        ]["snapshot"]["company_name"],
                        "compatibility_score": str(
                            pair_by_assignment[(student_id, vacancy_id)]["score"]
                        ),
                    }
                    for student_id, vacancy_id in sorted(assignment_set)
                ]
                previous_assignments = (
                    assignment_set if outcome == OptimizationStatus.OPTIMAL else None
                )
                coverage: int | None = len(indices)
                compatibility_score: str | None = str(score)
                normalized_objective: str | None = str(normalized)
            else:
                changed_assignments = None
                assignment_pairs = []
                previous_assignments = None
                coverage = None
                compatibility_score = None
                normalized_objective = None

            results.append(
                {
                    "name": scenario.name.strip(),
                    "coverage_weight": str(scenario.coverage_weight),
                    "compatibility_weight": str(scenario.compatibility_weight),
                    "status": outcome.value,
                    "coverage": coverage,
                    "compatibility_score_sum": compatibility_score,
                    "normalized_objective": normalized_objective,
                    "changed_assignments": changed_assignments,
                    "assignments": assignment_pairs,
                }
            )
            if outcome != OptimizationStatus.OPTIMAL:
                messages.append(
                    f"{scenario.name.strip()}: estado {outcome.value}; "
                    "el resultado no está certificado como óptimo."
                )

        for scenario in request.scenarios[len(results):]:
            results.append(
                {
                    "name": scenario.name.strip(),
                    "coverage_weight": str(scenario.coverage_weight),
                    "compatibility_weight": str(scenario.compatibility_weight),
                    "status": OptimizationStatus.UNRESOLVED.value,
                    "coverage": None,
                    "compatibility_score_sum": None,
                    "normalized_objective": None,
                    "changed_assignments": None,
                    "assignments": [],
                }
            )

    complete = (
        completed_scenarios == len(request.scenarios)
        and all(
            scenario["status"] == OptimizationStatus.OPTIMAL.value
            for scenario in results
        )
    )
    runtime = Decimal(str(perf_counter() - started)).quantize(Decimal("0.0001"))
    solver_message = (
        "Todos los escenarios alcanzaron optimalidad."
        if complete
        else "Comparación incompleta. " + " ".join(messages)
    )
    comparison = OptimizationScenarioComparison(
        call_id=call.id,
        requested_by_user_id=actor.id,
        solver=SOLVER_NAME,
        status="complete" if complete else "incomplete",
        eligible_pair_count=len(pairs),
        time_limit_seconds=request.time_limit_seconds,
        requested_scenarios=len(request.scenarios),
        completed_scenarios=completed_scenarios,
        runtime_seconds=runtime,
        matching_run_ids=sorted(request.matching_run_ids),
        scenario_inputs=[
            {
                "name": scenario.name.strip(),
                "coverage_weight": str(scenario.coverage_weight),
                "compatibility_weight": str(scenario.compatibility_weight),
            }
            for scenario in request.scenarios
        ],
        results_snapshot=results,
        solver_message=solver_message,
    )
    db.add(comparison)
    try:
        db.flush()
        db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="optimization.scenario_comparison.created",
                entity_type="optimization_scenario_comparison",
                entity_id=str(comparison.id),
                details={
                    "call_id": call.id,
                    "status": comparison.status,
                    "scenario_count": len(results),
                    "eligible_pair_count": len(pairs),
                },
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar la comparación de escenarios.",
        ) from exc
    db.refresh(comparison)
    return _scenario_comparison_response(comparison)


def list_scenario_comparisons(
    db: Session,
    call_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[OptimizationScenarioComparisonSummary], int]:
    if db.get(Call, call_id) is None:
        raise _not_found("Convocatoria")
    statement = (
        select(OptimizationScenarioComparison)
        .where(OptimizationScenarioComparison.call_id == call_id)
        .order_by(
            OptimizationScenarioComparison.created_at.desc(),
            OptimizationScenarioComparison.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    rows = list(db.scalars(statement))
    total = db.scalar(
        select(func.count(OptimizationScenarioComparison.id)).where(
            OptimizationScenarioComparison.call_id == call_id
        )
    ) or 0
    return [
        OptimizationScenarioComparisonSummary(
            comparison_id=comparison.id,
            call_id=comparison.call_id,
            solver=comparison.solver,
            status=comparison.status,
            eligible_pair_count=comparison.eligible_pair_count,
            requested_scenarios=comparison.requested_scenarios,
            completed_scenarios=comparison.completed_scenarios,
            runtime_seconds=comparison.runtime_seconds,
            created_at=comparison.created_at,
        )
        for comparison in rows
    ], total


def get_scenario_comparison(
    db: Session,
    comparison_id: int,
) -> OptimizationScenarioComparisonResponse:
    comparison = db.get(OptimizationScenarioComparison, comparison_id)
    if comparison is None:
        raise _not_found("Comparación de escenarios")
    return _scenario_comparison_response(comparison)


def _pareto_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    frontier: list[dict[str, Any]] = []
    best_compatibility: Decimal | None = None
    for point in sorted(points, key=lambda item: item["coverage"], reverse=True):
        score = Decimal(point["compatibility_score_sum"])
        if best_compatibility is None or score > best_compatibility:
            frontier.append(point)
            best_compatibility = score
    return sorted(frontier, key=lambda item: item["coverage"])


def create_pareto_frontier(
    db: Session,
    call_id: int,
    request: ParetoFrontierRequest,
    *,
    actor: User,
) -> ParetoFrontierResponse:
    call, vacancies, pairs = _prepare_analysis_inputs(
        db,
        call_id=call_id,
        matching_run_ids=request.matching_run_ids,
    )
    vacancy_capacities = {vacancy.id: vacancy.capacity for vacancy in vacancies}
    coverage_limit = min(
        len(call.students),
        sum(vacancy_capacities.values()),
    )
    runtime_started = perf_counter()
    candidate_points: list[dict[str, Any]] = []
    evaluated_coverage_levels = 0
    max_coverage: int | None = None
    complete = True
    coverage_levels_limit = min(
        MAX_PARETO_COVERAGE_LEVELS,
        request.time_limit_seconds * 4,
    )
    solver_message = "Frontera exacta calculada para todos los niveles de cobertura factibles."

    if not pairs:
        max_coverage = 0
        evaluated_coverage_levels = 1
        candidate_points.append(
            {"coverage": 0, "compatibility_score_sum": "0"}
        )
    else:
        initial_request = OptimizationRequest(
            matching_run_ids=request.matching_run_ids,
            method=OptimizationMethod.LEXICOGRAPHIC,
            time_limit_seconds=request.time_limit_seconds,
        )
        initial_status, maximum_assignment_indices, initial_message = _solve_model(
            pairs,
            student_ids=[student.id for student in call.students],
            vacancy_capacities=vacancy_capacities,
            request=initial_request,
        )
        if initial_status != OptimizationStatus.OPTIMAL:
            complete = False
            solver_message = (
                "No se pudo demostrar la cobertura máxima; no se publica una frontera "
                f"no certificada. Solver: {initial_message}"
            )
        else:
            max_coverage = len(maximum_assignment_indices)
            maximum_score = sum(
                (pairs[index]["score"] for index in maximum_assignment_indices),
                start=ZERO,
            )
            candidate_points.append(
                {
                    "coverage": max_coverage,
                    "compatibility_score_sum": str(maximum_score),
                }
            )
            evaluated_coverage_levels = 1

            if max_coverage > 0:
                model, assignment_count, compatibility_score = _build_assignment_model(
                    pairs,
                    vacancy_capacities=vacancy_capacities,
                )
                model.coverage_target = pyo.Param(initialize=0, mutable=True)
                model.coverage_constraint = pyo.Constraint(
                    expr=assignment_count == model.coverage_target
                )
                model.objective = pyo.Objective(
                    expr=compatibility_score,
                    sense=pyo.maximize,
                )
                solver = pyo.SolverFactory(SOLVER_NAME)
                if solver is None or not solver.available(exception_flag=False):
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=f"El solver {SOLVER_NAME} no está instalado o disponible.",
                    )

                for coverage in range(max_coverage - 1, -1, -1):
                    if evaluated_coverage_levels >= coverage_levels_limit:
                        complete = False
                        solver_message = (
                            "Análisis parcial: se alcanzó el límite de "
                            f"{coverage_levels_limit} niveles de cobertura para este límite de tiempo."
                        )
                        break
                    remaining = request.time_limit_seconds - (
                        perf_counter() - runtime_started
                    )
                    if remaining <= 0:
                        complete = False
                        solver_message = (
                            "Análisis parcial: se agotó el límite global de tiempo "
                            "antes de certificar todos los niveles."
                        )
                        break
                    model.coverage_target.set_value(coverage)
                    try:
                        levels_remaining = coverage + 1
                        level_time_limit = remaining / levels_remaining
                        result = _solve_once(solver, model, level_time_limit)
                    except ApplicationError as exc:
                        complete = False
                        solver_message = (
                            f"Análisis parcial: HiGHS no pudo resolver cobertura "
                            f"{coverage}: {exc}"
                        )
                        break
                    indices = _extract_solution(model)
                    outcome = _result_status(result, bool(indices) or coverage == 0)
                    if outcome != OptimizationStatus.OPTIMAL or len(indices) != coverage:
                        complete = False
                        solver_message = (
                            f"Análisis parcial: no se pudo certificar la compatibilidad "
                            f"máxima para cobertura {coverage}; estado "
                            f"{result.solver.termination_condition}."
                        )
                        break
                    score = sum(
                        (pairs[index]["score"] for index in indices),
                        start=ZERO,
                    )
                    candidate_points.append(
                        {
                            "coverage": coverage,
                            "compatibility_score_sum": str(score),
                        }
                    )
                    evaluated_coverage_levels += 1

    frontier = _pareto_points(candidate_points)
    runtime = Decimal(str(perf_counter() - runtime_started)).quantize(
        Decimal("0.0001")
    )
    analysis = ParetoFrontierAnalysis(
        call_id=call.id,
        requested_by_user_id=actor.id,
        solver=SOLVER_NAME,
        status="complete" if complete else "incomplete",
        eligible_pair_count=len(pairs),
        coverage_limit=coverage_limit,
        max_coverage=max_coverage,
        evaluated_coverage_levels=evaluated_coverage_levels,
        time_limit_seconds=request.time_limit_seconds,
        runtime_seconds=runtime,
        matching_run_ids=sorted(request.matching_run_ids),
        frontier_snapshot=frontier,
        solver_message=solver_message,
    )
    db.add(analysis)
    try:
        db.flush()
        db.add(
            AuditLog(
                actor_user_id=actor.id,
                action="optimization.pareto_frontier.created",
                entity_type="pareto_frontier_analysis",
                entity_id=str(analysis.id),
                details={
                    "call_id": call.id,
                    "status": analysis.status,
                    "eligible_pair_count": analysis.eligible_pair_count,
                    "frontier_point_count": len(frontier),
                },
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se pudo guardar el análisis de frontera de Pareto.",
        ) from exc
    db.refresh(analysis)
    return _pareto_frontier_response(analysis)


def list_pareto_frontiers(
    db: Session,
    call_id: int,
    *,
    limit: int,
    offset: int,
) -> tuple[list[ParetoFrontierSummary], int]:
    if db.get(Call, call_id) is None:
        raise _not_found("Convocatoria")
    statement = (
        select(ParetoFrontierAnalysis)
        .where(ParetoFrontierAnalysis.call_id == call_id)
        .order_by(
            ParetoFrontierAnalysis.created_at.desc(),
            ParetoFrontierAnalysis.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    rows = list(db.scalars(statement))
    total = db.scalar(
        select(func.count(ParetoFrontierAnalysis.id)).where(
            ParetoFrontierAnalysis.call_id == call_id
        )
    ) or 0
    return [
        ParetoFrontierSummary(
            analysis_id=analysis.id,
            call_id=analysis.call_id,
            solver=analysis.solver,
            status=analysis.status,
            eligible_pair_count=analysis.eligible_pair_count,
            coverage_limit=analysis.coverage_limit,
            max_coverage=analysis.max_coverage,
            evaluated_coverage_levels=analysis.evaluated_coverage_levels,
            runtime_seconds=analysis.runtime_seconds,
            created_at=analysis.created_at,
        )
        for analysis in rows
    ], total


def get_pareto_frontier(
    db: Session,
    analysis_id: int,
) -> ParetoFrontierResponse:
    analysis = db.get(ParetoFrontierAnalysis, analysis_id)
    if analysis is None:
        raise _not_found("Análisis de frontera de Pareto")
    return _pareto_frontier_response(analysis)
